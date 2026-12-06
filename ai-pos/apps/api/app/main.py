"""FastAPI control plane. The worker runs graphs; this process records intent and resumes interrupts."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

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


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    runtime = await AppRuntime.open()
    app.state.runtime = runtime
    app.state.portfolio = Portfolio(runtime)
    try:
        yield
    finally:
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


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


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


async def _with_datetimes(payload: dict[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
    from datetime import datetime

    for field in fields:
        value = payload.get(field)
        if isinstance(value, str):
            payload[field] = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return payload
