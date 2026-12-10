"""FastAPI control plane. The worker runs graphs; this process records intent and resumes interrupts."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from aipos.autonomy.scheduler import run_due, trigger_schedule
from aipos.console import Console
from aipos.errors import DomainError
from aipos.portfolio import Portfolio
from aipos.runtime import AppRuntime
from aipos.security.secrets import api_key_matches
from contracts.budget import Proposal
from contracts.work import StageTransitionIn, VentureCreate, WorkItemCreate


class WorkBody(WorkItemCreate):
    venture_id: UUID


class WeeklyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator_hours: Decimal = Field(ge=0)
    proposals: list[Proposal] = Field(default_factory=list)


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str
    args: dict[str, Any] | None = None
    reason: str | None = None


class DirectiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(min_length=1)


class GoalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thesis: str = Field(min_length=1)


class PriorityBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: int = Field(ge=0, le=100)


class StatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["hold", "active"]


class BudgetAdjustBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["usd", "cash_cents", "operator_hours", "tokens"]
    new_cap: Decimal = Field(ge=0)
    reason: str = Field(min_length=1)


class ProposalBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["scale_venture", "kill_venture"]
    reason: str = Field(min_length=1)


class RegistryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    yaml: str = Field(min_length=1)


class AddUnitBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    slug: str = Field(min_length=1, max_length=120)
    venture_type: str = Field(min_length=1)
    thesis: str = Field(min_length=1)


class CadenceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cadence: Literal["daily", "weekly", "off"]


class RepoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = ""


logger = logging.getLogger("aipos.api")


async def _schedule_loop(runtime: AppRuntime) -> None:
    while True:
        try:
            await run_due(runtime)
        except Exception:
            logger.exception("schedule loop failed")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    runtime = await AppRuntime.open()
    app.state.runtime = runtime
    app.state.portfolio = Portfolio(runtime)
    # Render free instances sleep, so the $0 deploy sets AIPOS_SCHEDULER=external
    # and GitHub Actions calls /schedule/daily and /schedule/weekly instead.
    task: asyncio.Task[None] | None = None
    if runtime.settings.runs_inline_scheduler:
        task = asyncio.create_task(_schedule_loop(runtime))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
        await runtime.aclose()


app = FastAPI(title="AI-POS", version="0.1.0", lifespan=lifespan)


@app.exception_handler(DomainError)
async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.as_dict())


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "code": "VALIDATION_ERROR",
            "message": "request failed validation",
            "details": {"errors": exc.errors()},
        },
    )


@app.middleware("http")
async def authenticate(request: Request, call_next: Any) -> Any:
    if request.url.path in {"/health", "/ready", "/openapi.json", "/docs", "/redoc"}:
        return await call_next(request)
    runtime: AppRuntime | None = getattr(request.app.state, "runtime", None)
    if runtime is None:
        return JSONResponse(
            status_code=503,
            content={"code": "STARTING", "message": "runtime is not ready", "details": {}},
        )
    presented = request.headers.get("x-api-key", "")
    if not presented and request.headers.get("authorization", "").lower().startswith("bearer "):
        presented = request.headers.get("authorization", "")[7:]
    if not api_key_matches(presented, runtime.settings):
        return JSONResponse(
            status_code=401,
            content={
                "code": "UNAUTHORIZED",
                "message": "missing or invalid API key",
                "details": {},
            },
        )
    return await call_next(request)


def portfolio(request: Request) -> Portfolio:
    return request.app.state.portfolio


def console(request: Request) -> Console:
    service = getattr(request.app.state, "console", None)
    if service is None:
        service = Console(request.app.state.runtime)
        request.app.state.console = service
    return service


@app.get("/health")
async def health() -> dict[str, str]:
    # Does not touch Postgres. A Render cold start can answer this before Neon wakes.
    return {"status": "ok"}


@app.post("/schedule/daily")
async def schedule_daily(request: Request) -> dict[str, Any]:
    return await trigger_schedule(request.app.state.runtime, "daily")


@app.post("/schedule/weekly")
async def schedule_weekly(request: Request) -> dict[str, Any]:
    return await trigger_schedule(request.app.state.runtime, "weekly")


@app.get("/ready")
async def ready(request: Request) -> dict[str, str]:
    runtime: AppRuntime = request.app.state.runtime
    async with runtime.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.post("/ventures", status_code=201)
async def create_venture(body: VentureCreate, request: Request) -> dict[str, Any]:
    return await portfolio(request).create_venture(body)


@app.get("/ventures")
async def list_ventures(request: Request) -> list[dict[str, Any]]:
    return await portfolio(request).list_ventures()


@app.get("/ventures/{venture_id}")
async def get_venture(venture_id: UUID, request: Request) -> dict[str, Any]:
    return await portfolio(request).get_venture(venture_id)


@app.post("/ventures/{venture_id}/kill-criteria", status_code=201)
async def add_kill_criterion(venture_id: UUID, request: Request) -> dict[str, Any]:
    payload = await request.json()
    if isinstance(payload.get("deadline"), str):
        from datetime import datetime

        payload["deadline"] = datetime.fromisoformat(payload["deadline"].replace("Z", "+00:00"))
    return await portfolio(request).add_kill_criterion(venture_id, payload)


@app.post("/ventures/{venture_id}/stage-transitions")
async def transition(venture_id: UUID, body: StageTransitionIn, request: Request) -> dict[str, Any]:
    return await portfolio(request).transition(venture_id, body)


@app.post("/ventures/{venture_id}/claims", status_code=201)
async def add_claim(venture_id: UUID, request: Request) -> dict[str, Any]:
    payload = await _with_datetimes(await request.json(), ("fetched_at",))
    return await portfolio(request).add_claim(venture_id, payload)


@app.post("/ventures/{venture_id}/ledger-entries", status_code=201)
async def add_ledger(venture_id: UUID, request: Request) -> dict[str, Any]:
    payload = await _with_datetimes(await request.json(), ("fetched_at",))
    return await portfolio(request).add_ledger_entry(venture_id, payload)


@app.get("/ventures/{venture_id}/feasible-set")
async def feasible(venture_id: UUID, request: Request) -> dict[str, Any]:
    return await portfolio(request).feasible_set(venture_id)


@app.post("/work-items", status_code=201)
async def create_work_item(body: WorkBody, request: Request) -> dict[str, Any]:
    return await portfolio(request).create_work_item(body.venture_id, body)


@app.get("/work-items/{work_item_id}")
async def get_work_item(work_item_id: UUID, request: Request) -> dict[str, Any]:
    return await portfolio(request).get_work_item(work_item_id)


@app.post("/work-items/{work_item_id}/ack")
async def acknowledge(work_item_id: UUID, request: Request) -> dict[str, Any]:
    return await portfolio(request).acknowledge(work_item_id)


@app.post("/work-items/{work_item_id}/replan")
async def replan(work_item_id: UUID, request: Request) -> dict[str, Any]:
    return await portfolio(request).replan(work_item_id)


@app.get("/approvals")
async def list_approvals(request: Request) -> list[dict[str, Any]]:
    return await portfolio(request).list_approvals()


@app.post("/approvals/{approval_id}/decision")
async def decide(approval_id: UUID, body: DecisionBody, request: Request) -> dict[str, Any]:
    return await portfolio(request).decide(approval_id, body.decision, body.args, body.reason)


@app.post("/portfolio/weekly-plan")
async def weekly(body: WeeklyBody, request: Request) -> dict[str, Any]:
    return await portfolio(request).weekly_plan(body.proposals, body.operator_hours)


@app.get("/console/portfolio")
async def console_portfolio(request: Request) -> dict[str, Any]:
    return await console(request).portfolio_overview()


@app.get("/console/ventures/{venture_id}")
async def console_unit(venture_id: UUID, request: Request) -> dict[str, Any]:
    return await console(request).unit(venture_id)


@app.get("/console/approvals")
async def console_approvals(request: Request) -> list[dict[str, Any]]:
    return await console(request).approvals()


@app.get("/console/ops")
async def console_ops(request: Request) -> dict[str, Any]:
    return await console(request).ops()


@app.post("/ventures/{venture_id}/directives", status_code=201)
async def add_directive(venture_id: UUID, body: DirectiveBody, request: Request) -> dict[str, Any]:
    return await console(request).directive(venture_id, body.body)


@app.post("/ventures/{venture_id}/goal")
async def set_goal(venture_id: UUID, body: GoalBody, request: Request) -> dict[str, Any]:
    return await console(request).set_goal(venture_id, body.thesis)


@app.post("/ventures/{venture_id}/priority")
async def set_priority(venture_id: UUID, body: PriorityBody, request: Request) -> dict[str, Any]:
    return await console(request).set_priority(venture_id, body.priority)


@app.post("/ventures/{venture_id}/status")
async def set_status(venture_id: UUID, body: StatusBody, request: Request) -> dict[str, Any]:
    return await console(request).set_status(venture_id, body.status)


@app.post("/ventures/{venture_id}/budget-adjustments", status_code=202)
async def adjust_budget(
    venture_id: UUID, body: BudgetAdjustBody, request: Request
) -> dict[str, Any]:
    return await console(request).adjust_budget(
        venture_id, kind=body.kind, new_cap=body.new_cap, reason=body.reason
    )


@app.post("/ventures/{venture_id}/proposals", status_code=202)
async def propose(venture_id: UUID, body: ProposalBody, request: Request) -> dict[str, Any]:
    return await console(request).propose(venture_id, body.action, body.reason)


@app.post("/registry/import")
async def import_registry_route(body: RegistryBody, request: Request) -> dict[str, Any]:
    return await console(request).import_registry_text(body.yaml)


@app.post("/registry/ventures", status_code=201)
async def add_unit(body: AddUnitBody, request: Request) -> dict[str, Any]:
    return await console(request).add_unit(
        name=body.name, slug=body.slug, venture_type=body.venture_type, thesis=body.thesis
    )


@app.post("/ventures/{venture_id}/cadence")
async def set_cadence(venture_id: UUID, body: CadenceBody, request: Request) -> dict[str, Any]:
    return await console(request).set_cadence(venture_id, body.cadence)


@app.post("/ventures/{venture_id}/repo")
async def set_repo(venture_id: UUID, body: RepoBody, request: Request) -> dict[str, Any]:
    return await console(request).set_repo_url(venture_id, body.url)


@app.post("/ventures/{venture_id}/kill-criteria/{criterion_id}/confirm")
async def confirm_kill(venture_id: UUID, criterion_id: UUID, request: Request) -> dict[str, Any]:
    return await console(request).confirm_kill(venture_id, criterion_id)


@app.post("/ventures/{venture_id}/goal-draft/confirm")
async def confirm_goal(venture_id: UUID, request: Request) -> dict[str, Any]:
    return await console(request).confirm_goal(venture_id)


async def _with_datetimes(payload: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    from datetime import datetime

    for field in fields:
        value = payload.get(field)
        if isinstance(value, str):
            payload[field] = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return payload
