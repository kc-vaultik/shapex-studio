"""Read models and operator commands for the console.

Mutations call the policy gateway or enqueue a gated work item. They do not
write venture state on a side path.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.budgets.service import audit
from aipos.errors import DomainError
from aipos.gateway.policy import AgentIdentity, VentureContext, usd_estimate
from aipos.ledger.orm import (
    AgentRun,
    ApprovalDecision,
    ApprovalRequest,
    AuditEvent,
    BudgetAccount,
    CompletionReceipt,
    ConnectorRun,
    CostEvent,
    HandoffEvent,
    KillCriterion,
    LedgerEntry,
    SharedMemoryItem,
    Venture,
    WorkItem,
)
from aipos.ledger.seed import OPERATOR_ID
from aipos.portfolio import Portfolio
from aipos.registry.importer import github_repo_slug, import_registry, parse_registry
from aipos.runtime import AppRuntime
from contracts.enums import LEGAL_STAGE_TRANSITIONS
from contracts.work import WorkItemCreate

ZERO = Decimal("0")
FRESH = timedelta(days=7)
AGING = timedelta(days=21)


class Console:
    def __init__(self, runtime: AppRuntime) -> None:
        self.rt = runtime
        self.portfolio = Portfolio(runtime)

    async def portfolio_overview(self) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            ventures = list(
                (
                    await session.execute(
                        select(Venture).order_by(Venture.priority.desc(), Venture.name)
                    )
                ).scalars()
            )
            cards = [await self._card(session, venture) for venture in ventures]
        alerts = [alert for card in cards for alert in card["alerts"]]
        return {"ventures": cards, "alert_count": len(alerts)}

    async def unit(self, venture_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            venture = await session.get(Venture, venture_id)
            if venture is None:
                raise DomainError("VENTURE_MISSING", "venture not found", status=404)
            card = await self._card(session, venture)
            criteria = list(
                (
                    await session.execute(
                        select(KillCriterion)
                        .where(KillCriterion.venture_id == venture.id)
                        .order_by(KillCriterion.deadline)
                    )
                ).scalars()
            )
            works = list(
                (
                    await session.execute(
                        select(WorkItem)
                        .where(WorkItem.venture_id == venture.id)
                        .order_by(WorkItem.created_at.desc())
                    )
                ).scalars()
            )
            work_ids = [work.id for work in works]
            receipts = (
                {
                    row.work_item_id: row
                    for row in (
                        await session.execute(
                            select(CompletionReceipt).where(
                                CompletionReceipt.work_item_id.in_(work_ids)
                            )
                        )
                    ).scalars()
                }
                if work_ids
                else {}
            )
            handoffs = (
                list(
                    (
                        await session.execute(
                            select(HandoffEvent)
                            .where(HandoffEvent.work_item_id.in_(work_ids))
                            .order_by(HandoffEvent.created_at.desc())
                        )
                    ).scalars()
                )
                if work_ids
                else []
            )
            latest_handoff: dict[UUID, HandoffEvent] = {}
            for event in handoffs:
                latest_handoff.setdefault(event.work_item_id, event)
            runs = list(
                (
                    await session.execute(
                        select(AgentRun)
                        .where(AgentRun.venture_id == venture.id)
                        .order_by(AgentRun.created_at.desc())
                        .limit(40)
                    )
                ).scalars()
            )
            ledger = list(
                (
                    await session.execute(
                        select(LedgerEntry)
                        .where(LedgerEntry.venture_id == venture.id)
                        .order_by(LedgerEntry.fetched_at.desc())
                    )
                ).scalars()
            )
            drafts = list(
                (
                    await session.execute(
                        select(SharedMemoryItem)
                        .where(
                            SharedMemoryItem.venture_id == venture.id,
                            SharedMemoryItem.kind == "goal_draft",
                        )
                        .order_by(SharedMemoryItem.created_at.desc())
                    )
                ).scalars()
            )
            connector_rows = list(
                (
                    await session.execute(
                        select(ConnectorRun)
                        .where(ConnectorRun.venture_id == venture.id)
                        .order_by(ConnectorRun.created_at.desc())
                    )
                ).scalars()
            )
            latest_connectors: dict[str, ConnectorRun] = {}
            for row in connector_rows:
                latest_connectors.setdefault(row.connector, row)
            directives = list(
                (
                    await session.execute(
                        select(SharedMemoryItem)
                        .where(
                            SharedMemoryItem.venture_id == venture.id,
                            SharedMemoryItem.kind == "directive",
                        )
                        .order_by(SharedMemoryItem.created_at.desc())
                    )
                ).scalars()
            )
            allowed = LEGAL_STAGE_TRANSITIONS[venture.stage]
            proposals = []
            if "scale" in allowed:
                proposals.append("scale_venture")
            if "kill" in allowed:
                proposals.append("kill_venture")
            if "spinout" in allowed:
                proposals.append("scale_venture")
        return {
            **card,
            "kill_criteria": [_kill(row) for row in criteria],
            "work_items": [
                _work(work, receipts.get(work.id), latest_handoff.get(work.id)) for work in works
            ],
            "agent_runs": [_run(run, self.rt.settings.phoenix_ui) for run in runs],
            "ledger": [_metric(row) for row in ledger],
            "directives": [
                {
                    "id": str(item.id),
                    "text": str((item.body or {}).get("text", "")),
                    "created_at": _iso(item.created_at),
                }
                for item in directives
            ],
            "legal_proposals": proposals,
            "goal_draft": _goal_draft(drafts),
            "connectors": [_connector(row) for row in latest_connectors.values()],
        }

    async def approvals(self) -> list[dict[str, Any]]:
        async with self.rt.session_factory() as session:
            requests = list(
                (
                    await session.execute(
                        select(ApprovalRequest).order_by(ApprovalRequest.created_at.desc())
                    )
                ).scalars()
            )
            decisions = {
                row.request_id: row
                for row in (await session.execute(select(ApprovalDecision))).scalars()
            }
            now = datetime.now(UTC)
            views = []
            for request in requests:
                decision = decisions.get(request.id)
                if decision is not None:
                    status = decision.decision
                elif request.timeout_at <= now:
                    status = "hold"
                else:
                    status = "pending"
                venture = await session.get(Venture, request.venture_id)
                work = await session.get(WorkItem, request.work_item_id)
                views.append(
                    {
                        "id": str(request.id),
                        "work_item_id": str(request.work_item_id),
                        "venture_id": str(request.venture_id),
                        "venture_name": venture.name if venture else "",
                        "venture_stage": venture.stage if venture else "",
                        "objective": work.objective if work else "",
                        "action_class": request.action_class,
                        "args": request.args,
                        "status": status,
                        "idempotency_key": request.idempotency_key,
                        "timeout_at": _iso(request.timeout_at),
                        "created_at": _iso(request.created_at),
                    }
                )
        return views

    async def ops(self) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            works = list(
                (
                    await session.execute(
                        select(WorkItem).order_by(WorkItem.updated_at.desc()).limit(80)
                    )
                ).scalars()
            )
            names = {row.id: row.name for row in (await session.execute(select(Venture))).scalars()}
            by_venture = (
                await session.execute(
                    select(
                        CostEvent.venture_id,
                        func.coalesce(func.sum(CostEvent.usd), 0),
                        func.coalesce(func.sum(CostEvent.input_tokens), 0),
                        func.coalesce(func.sum(CostEvent.output_tokens), 0),
                    ).group_by(CostEvent.venture_id)
                )
            ).all()
            by_model = (
                await session.execute(
                    select(
                        CostEvent.model,
                        func.coalesce(func.sum(CostEvent.usd), 0),
                        func.coalesce(func.sum(CostEvent.input_tokens), 0),
                        func.coalesce(func.sum(CostEvent.output_tokens), 0),
                    ).group_by(CostEvent.model)
                )
            ).all()
            denials = list(
                (
                    await session.execute(
                        select(AuditEvent)
                        .where(AuditEvent.kind == "deny")
                        .order_by(AuditEvent.created_at.desc())
                        .limit(40)
                    )
                ).scalars()
            )
            audit_rows = list(
                (
                    await session.execute(
                        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(80)
                    )
                ).scalars()
            )
        return {
            "workflows": [
                {
                    "id": str(work.id),
                    "venture_id": str(work.venture_id),
                    "venture_name": names.get(work.venture_id, ""),
                    "status": work.status,
                    "objective": work.objective,
                    "proposed_action": work.proposed_action,
                    "updated_at": _iso(work.updated_at),
                }
                for work in works
            ],
            "cost_by_venture": [
                {
                    "venture_id": str(row[0]) if row[0] else None,
                    "venture_name": names.get(row[0], "") if row[0] else "",
                    "usd": str(row[1]),
                    "input_tokens": int(row[2]),
                    "output_tokens": int(row[3]),
                }
                for row in by_venture
            ],
            "cost_by_model": [
                {
                    "model": row[0],
                    "usd": str(row[1]),
                    "input_tokens": int(row[2]),
                    "output_tokens": int(row[3]),
                }
                for row in by_model
            ],
            "denials": [_audit(row, names) for row in denials],
            "audit": [_audit(row, names) for row in audit_rows],
        }

    async def directive(self, venture_id: UUID, body: str) -> dict[str, Any]:
        return await self._operator_tool(
            venture_id,
            "record_directive",
            {"body": body},
            f"directive:{venture_id}:{uuid4()}",
        )

    async def set_goal(self, venture_id: UUID, thesis: str) -> dict[str, Any]:
        return await self._operator_tool(
            venture_id,
            "set_goal",
            {"thesis": thesis},
            f"goal:{venture_id}:{uuid4()}",
        )

    async def set_priority(self, venture_id: UUID, priority: int) -> dict[str, Any]:
        return await self._operator_tool(
            venture_id,
            "set_priority",
            {"priority": priority},
            f"priority:{venture_id}:{uuid4()}",
        )

    async def set_status(self, venture_id: UUID, status: str) -> dict[str, Any]:
        return await self._operator_tool(
            venture_id,
            "set_unit_status",
            {"status": status},
            f"status:{venture_id}:{status}:{uuid4()}",
        )

    async def adjust_budget(
        self, venture_id: UUID, *, kind: str, new_cap: Decimal, reason: str
    ) -> dict[str, Any]:
        """Enqueue a gated raise. The cap changes only after the operator approves the interrupt."""
        if not reason.strip():
            raise DomainError("VALIDATION_ERROR", "a reason is required", status=422)
        return await self.portfolio.create_work_item(
            venture_id,
            WorkItemCreate(
                objective=f"Adjust {kind} cap to {new_cap}: {reason.strip()}",
                estimated_usd=Decimal("0"),
                estimated_tokens=0,
                public_acceptance_criteria=["cap change matches the operator request"],
                proposed_action="raise_budget",
                action_args={
                    "kind": kind,
                    "new_cap": str(new_cap),
                    "usd": "0",
                    "reason": reason.strip(),
                },
            ),
        )

    async def propose(self, venture_id: UUID, action: str, reason: str) -> dict[str, Any]:
        if action not in {"scale_venture", "kill_venture"}:
            raise DomainError(
                "VALIDATION_ERROR", "proposal must be scale_venture or kill_venture", status=422
            )
        if not reason.strip():
            raise DomainError("VALIDATION_ERROR", "a reason is required", status=422)
        target = "scale" if action == "scale_venture" else "kill"
        async with self.rt.session_factory() as session:
            venture = await session.get(Venture, venture_id)
            if venture is None:
                raise DomainError("VENTURE_MISSING", "venture not found", status=404)
            if target not in LEGAL_STAGE_TRANSITIONS[venture.stage]:
                raise DomainError(
                    "ILLEGAL_STAGE_TRANSITION",
                    f"cannot propose {target} from {venture.stage}",
                    status=422,
                    details={"from": venture.stage, "to": target},
                )
        return await self.portfolio.create_work_item(
            venture_id,
            WorkItemCreate(
                objective=reason.strip(),
                estimated_usd=Decimal("0"),
                estimated_tokens=0,
                public_acceptance_criteria=["proposal matches the pre-registered stage gate"],
                proposed_action=action,
                action_args={"reason": reason.strip(), "usd": "0"},
            ),
        )

    async def _operator_tool(
        self, venture_id: UUID, tool_name: str, args: dict[str, Any], idempotency_key: str
    ) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = await session.get(Venture, venture_id)
                if venture is None:
                    raise DomainError("VENTURE_MISSING", "venture not found", status=404)
                result = await self.rt.gateway.invoke(
                    session,
                    identity=AgentIdentity(
                        agent_name="control_plane",
                        run_id=uuid4(),
                        venture_id=venture.id,
                        operator_id=OPERATOR_ID,
                    ),
                    venture=VentureContext(
                        venture_id=venture.id,
                        stage=venture.stage,
                        venture_type=venture.venture_type,
                        bucket=venture.bucket or "",
                    ),
                    tool_name=tool_name,
                    args=args,
                    estimate=usd_estimate(ZERO),
                    approval=None,
                    idempotency_key=idempotency_key,
                    work_item_id=None,
                )
        if result["status"] != "ok":
            raise DomainError(
                "GATEWAY_BLOCKED",
                "the policy gateway did not allow this operator action",
                status=409,
                details=result,
            )
        return {"status": "ok", "tool": tool_name, "output": result["output"]}

    async def import_registry_text(self, yaml_text: str) -> dict[str, Any]:
        document = parse_registry(yaml_text)
        async with self.rt.session_factory() as session:
            async with session.begin():
                result = await import_registry(session, document)
                await audit(
                    session,
                    "import_registry",
                    actor="operator",
                    payload={"created": result["created"], "updated": result["updated"]},
                )
        return result

    async def add_unit(
        self, *, name: str, slug: str, venture_type: str, thesis: str
    ) -> dict[str, Any]:
        document = {
            "schema_version": 1,
            "ventures": [
                {
                    "name": name,
                    "slug": slug,
                    "venture_type": venture_type,
                    "thesis": thesis,
                    "bucket": None,
                    "stage": "idea",
                    "status": "hold",
                    "cadence": "off",
                    "budgets": {
                        "usd": 0,
                        "cash_cents": 0,
                        "operator_hours": 0,
                        "tokens": 0,
                    },
                }
            ],
        }
        async with self.rt.session_factory() as session:
            async with session.begin():
                result = await import_registry(session, document)
                await audit(
                    session,
                    "add_unit",
                    actor="operator",
                    payload={"slug": slug.strip(), "created": result["created"]},
                )
        return result

    async def set_cadence(self, venture_id: UUID, cadence: str) -> dict[str, Any]:
        if cadence not in {"daily", "weekly", "off"}:
            raise DomainError(
                "VALIDATION_ERROR", "cadence must be daily, weekly, or off", status=422
            )
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = await session.get(Venture, venture_id)
                if venture is None:
                    raise DomainError("VENTURE_MISSING", "venture not found", status=404)
                previous = venture.cadence
                venture.cadence = cadence
                await audit(
                    session,
                    "set_cadence",
                    actor="operator",
                    venture_id=venture.id,
                    payload={"from": previous, "to": cadence},
                )
        return {"ok": True, "cadence": cadence}

    async def set_repo_url(self, venture_id: UUID, url: str) -> dict[str, Any]:
        cleaned = url.strip()
        slug = github_repo_slug(cleaned) if cleaned else None
        if cleaned and slug is None:
            raise DomainError(
                "VALIDATION_ERROR",
                "repo URL must be a GitHub repository, like https://github.com/owner/name",
                status=422,
            )
        stored = f"https://github.com/{slug}" if slug else None
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = await session.get(Venture, venture_id)
                if venture is None:
                    raise DomainError("VENTURE_MISSING", "venture not found", status=404)
                config = dict(venture.connector_config or {})
                github = config.get("github")
                github_config = dict(github) if isinstance(github, dict) else {}
                github_config["repos"] = [slug] if slug else []
                config["github"] = github_config
                venture.connector_config = config
                discovery = dict(venture.discovery or {})
                discovery["repo_url"] = stored
                venture.discovery = discovery
                await audit(
                    session,
                    "set_repo_url",
                    actor="operator",
                    venture_id=venture.id,
                    payload={"repo_url": stored, "repo": slug},
                )
        return {"ok": True, "repo_url": stored, "repo": slug}

    async def confirm_kill(self, venture_id: UUID, criterion_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                row = await session.get(KillCriterion, criterion_id)
                if row is None or row.venture_id != venture_id:
                    raise DomainError("CRITERION_MISSING", "kill criterion not found", status=404)
                if row.status != "proposed":
                    raise DomainError(
                        "NOT_A_DRAFT", "only a proposed kill criterion can be confirmed", status=409
                    )
                row.status = "active"
                await audit(
                    session,
                    "confirm_kill_criterion",
                    actor="operator",
                    venture_id=venture_id,
                    payload={"criterion_id": str(criterion_id), "threshold": row.threshold},
                )
        return {"ok": True, "status": "active"}

    async def confirm_goal(self, venture_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            draft = (
                (
                    await session.execute(
                        select(SharedMemoryItem)
                        .where(
                            SharedMemoryItem.venture_id == venture_id,
                            SharedMemoryItem.kind == "goal_draft",
                        )
                        .order_by(SharedMemoryItem.created_at.desc())
                    )
                )
                .scalars()
                .first()
            )
            if draft is None:
                raise DomainError("GOAL_DRAFT_MISSING", "no proposed goal is on file", status=404)
            draft_id = draft.id
            text = str((draft.body or {}).get("text") or "").strip()
        if not text:
            raise DomainError("GOAL_DRAFT_MISSING", "the proposed goal is empty", status=422)
        result = await self.set_goal(venture_id, text)
        async with self.rt.session_factory() as session:
            async with session.begin():
                current = await session.get(SharedMemoryItem, draft_id)
                if current is not None:
                    body = dict(current.body or {})
                    body["proposed"] = False
                    body["confirmed"] = True
                    current.body = body
                await audit(
                    session,
                    "confirm_goal",
                    actor="operator",
                    venture_id=venture_id,
                    payload={"text": text},
                )
        return result

    async def _card(self, session: AsyncSession, venture: Venture) -> dict[str, Any]:
        accounts = list(
            (
                await session.execute(
                    select(BudgetAccount).where(BudgetAccount.venture_id == venture.id)
                )
            ).scalars()
        )
        criteria = list(
            (
                await session.execute(
                    select(KillCriterion).where(
                        KillCriterion.venture_id == venture.id, KillCriterion.status == "active"
                    )
                )
            ).scalars()
        )
        metrics = list(
            (
                await session.execute(
                    select(LedgerEntry).where(LedgerEntry.venture_id == venture.id)
                )
            ).scalars()
        )
        works = list(
            (
                await session.execute(
                    select(WorkItem.status).where(WorkItem.venture_id == venture.id)
                )
            ).scalars()
        )
        pending = (
            await session.execute(
                select(func.count())
                .select_from(ApprovalRequest)
                .outerjoin(ApprovalDecision, ApprovalDecision.request_id == ApprovalRequest.id)
                .where(ApprovalRequest.venture_id == venture.id, ApprovalDecision.id.is_(None))
            )
        ).scalar_one()
        alerts = _alerts(venture, accounts, criteria, metrics, list(works), int(pending))
        return {
            "id": str(venture.id),
            "slug": venture.slug,
            "name": venture.name,
            "venture_type": venture.venture_type,
            "bucket": venture.bucket,
            "stage": venture.stage,
            "status": venture.status,
            "cadence": venture.cadence,
            "loops": venture.status == "active" and venture.cadence in {"daily", "weekly"},
            "repo_url": _repo_url(venture),
            "priority": venture.priority,
            "thesis": venture.thesis,
            "health": _health(venture, alerts),
            "budgets": _budgets(accounts),
            "next_kill": _next_kill(criteria),
            "metrics": [_metric(row) for row in metrics],
            "alerts": alerts,
            "pending_approvals": int(pending),
        }


def _repo_url(venture: Venture) -> str | None:
    discovery = venture.discovery if isinstance(venture.discovery, dict) else {}
    value = discovery.get("repo_url")
    return value if isinstance(value, str) and value.strip() else None


def _goal_draft(rows: list[SharedMemoryItem]) -> dict[str, Any] | None:
    if not rows:
        return None
    body = rows[0].body or {}
    return {
        "text": str(body.get("text") or ""),
        "proposed": bool(body.get("proposed", True)),
    }


def _connector(row: ConnectorRun) -> dict[str, Any]:
    return {
        "connector": row.connector,
        "status": row.status,
        "detail": row.detail,
        "fact_count": row.fact_count,
        "created_at": _iso(row.created_at),
    }


def _budgets(accounts: list[BudgetAccount]) -> dict[str, dict[str, str]]:
    found = {row.kind: row for row in accounts}
    view: dict[str, dict[str, str]] = {}
    for kind in ("usd", "cash_cents", "operator_hours", "tokens"):
        row = found.get(kind)
        if row is None:
            view[kind] = {"cap": "0", "committed": "0", "reserved": "0", "remaining": "0"}
            continue
        cap = Decimal(row.cap_amount)
        committed = Decimal(row.committed_amount)
        reserved = Decimal(row.reserved_amount)
        view[kind] = {
            "cap": str(cap),
            "committed": str(committed),
            "reserved": str(reserved),
            "remaining": str(cap - committed - reserved),
        }
    return view


def _alerts(
    venture: Venture,
    accounts: list[BudgetAccount],
    criteria: list[KillCriterion],
    metrics: list[LedgerEntry],
    work_statuses: list[str],
    pending: int,
) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    now = datetime.now(UTC)
    for criterion in criteria:
        remaining = criterion.deadline - now
        if remaining < timedelta(0):
            alerts.append(
                {
                    "level": "critical",
                    "code": "kill_overdue",
                    "message": f"Kill date passed: {criterion.threshold}",
                }
            )
        elif remaining <= timedelta(days=7):
            alerts.append(
                {
                    "level": "critical",
                    "code": "kill_soon",
                    "message": f"Kill date within 7 days: {criterion.threshold}",
                }
            )
        elif remaining <= timedelta(days=21):
            alerts.append(
                {
                    "level": "watch",
                    "code": "kill_approaching",
                    "message": f"Kill date within 21 days: {criterion.threshold}",
                }
            )
    for metric in metrics:
        if _freshness(metric.fetched_at) == "stale":
            alerts.append(
                {
                    "level": "watch",
                    "code": "stale_metric",
                    "message": f"Stale metric: {metric.metric}",
                }
            )
    if "failed" in work_statuses:
        alerts.append(
            {"level": "critical", "code": "workflow_failed", "message": "A workflow failed"}
        )
    if pending:
        alerts.append(
            {
                "level": "watch",
                "code": "approval_waiting",
                "message": f"{pending} approval(s) waiting",
            }
        )
    for account in accounts:
        cap = Decimal(account.cap_amount)
        if cap <= 0:
            continue
        used = Decimal(account.committed_amount) + Decimal(account.reserved_amount)
        if used / cap >= Decimal("0.85"):
            alerts.append(
                {
                    "level": "watch",
                    "code": "budget_tight",
                    "message": f"{account.kind} budget is {used}/{cap}",
                }
            )
    if venture.status == "hold":
        alerts.append({"level": "watch", "code": "paused", "message": "Unit is paused"})
    return alerts


def _health(venture: Venture, alerts: list[dict[str, str]]) -> str:
    if venture.stage in {"kill", "archived"} or any(item["level"] == "critical" for item in alerts):
        return "critical"
    if venture.status == "hold" or alerts:
        return "watch"
    return "ok"


def _next_kill(criteria: list[KillCriterion]) -> dict[str, str] | None:
    active = [row for row in criteria if row.status == "active"]
    if not active:
        return None
    upcoming = min(active, key=lambda row: row.deadline)
    days = (upcoming.deadline - datetime.now(UTC)).total_seconds() / 86400
    return {
        "id": str(upcoming.id),
        "threshold": upcoming.threshold,
        "deadline": _iso(upcoming.deadline),
        "owner_role": upcoming.owner_role,
        "days_remaining": f"{days:.1f}",
    }


def _metric(row: LedgerEntry) -> dict[str, str]:
    return {
        "id": str(row.id),
        "metric": row.metric,
        "value": str(row.value),
        "unit": row.unit,
        "source": row.source,
        "method": row.method,
        "confidence": str(row.confidence),
        "fetched_at": _iso(row.fetched_at),
        "freshness": _freshness(row.fetched_at),
    }


def _freshness(fetched_at: datetime) -> str:
    age = datetime.now(UTC) - fetched_at
    if age <= FRESH:
        return "fresh"
    if age <= AGING:
        return "aging"
    return "stale"


def _kill(row: KillCriterion) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "threshold": row.threshold,
        "measurement": {"method": row.measurement_method, "ledger_selector": row.ledger_selector},
        "deadline": _iso(row.deadline),
        "owner_role": row.owner_role,
        "status": row.status,
        "days_remaining": f"{(row.deadline - datetime.now(UTC)).total_seconds() / 86400:.1f}",
    }


def _work(
    work: WorkItem, receipt: CompletionReceipt | None, handoff: HandoffEvent | None
) -> dict[str, Any]:
    return {
        "id": str(work.id),
        "objective": work.objective,
        "status": work.status,
        "proposed_action": work.proposed_action,
        "thread_id": work.thread_id,
        "handoff_status": handoff.status if handoff else None,
        "handoff_name": handoff.name if handoff else None,
        "receipt": receipt is not None,
        "receipt_acknowledged": bool(receipt and receipt.acknowledged_at),
        "trace_id": work.trace_id,
    }


def _run(run: AgentRun, phoenix_ui: str) -> dict[str, Any]:
    trace = run.trace_id
    return {
        "id": str(run.id),
        "agent_name": run.agent_name,
        "trace_id": trace,
        "trace_url": f"{phoenix_ui.rstrip('/')}/?trace_id={trace}" if trace else None,
        "output": run.output,
        "created_at": _iso(run.created_at),
    }


def _audit(row: AuditEvent, names: dict[UUID, str]) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "kind": row.kind,
        "actor": row.actor,
        "venture_id": str(row.venture_id) if row.venture_id else None,
        "venture_name": names.get(row.venture_id, "") if row.venture_id else "",
        "work_item_id": str(row.work_item_id) if row.work_item_id else None,
        "payload": row.payload,
        "created_at": _iso(row.created_at),
    }


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()
