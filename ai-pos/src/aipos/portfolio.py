"""Venture ledger and work-item API operations."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.agents.rubric import DEFAULT_HIDDEN_RUBRIC
from aipos.budgets.feasible import allocate_week, load_feasible_set, persist_snapshot
from aipos.budgets.service import commit_reservation, lock_account, remaining_of, reserve
from aipos.control_plane.runner import resume_work_item, start_work_item
from aipos.errors import BudgetExceeded, DomainError
from aipos.ledger.orm import (
    ApprovalDecision,
    ApprovalRequest,
    BudgetAccount,
    Claim,
    CompletionReceipt,
    HiddenRubric,
    Job,
    KillCriterion,
    LedgerEntry,
    StageHistory,
    Venture,
    WorkItem,
    utcnow,
)
from aipos.ledger.seed import OPERATOR_ID
from aipos.runtime import AppRuntime
from contracts.budget import Proposal
from contracts.enums import (
    LEGAL_STAGE_TRANSITIONS,
    STRATEGIC_BUCKETS,
    TERMINAL_STAGES,
    VentureStage,
)
from contracts.work import StageTransitionIn, VentureCreate, WorkItemCreate

ZERO = Decimal("0")


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _json(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json(item) for item in value]
    return value


class Portfolio:
    def __init__(self, runtime: AppRuntime) -> None:
        self.rt = runtime

    async def create_venture(self, body: VentureCreate) -> dict[str, Any]:
        if body.bucket not in STRATEGIC_BUCKETS:
            raise DomainError(
                "UNKNOWN_BUCKET", "bucket must be core, cashflow, option, or experiment", status=422
            )
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = Venture(
                    name=body.name.strip(),
                    venture_type=body.venture_type.value,
                    bucket=body.bucket,
                    stage=VentureStage.idea.value,
                    status="active",
                    thesis=body.thesis.strip(),
                    operator_id=OPERATOR_ID,
                )
                session.add(venture)
                await session.flush()
                for kind, amount in (
                    ("usd", body.budgets.usd),
                    ("cash_cents", Decimal(body.budgets.cash_cents)),
                    ("operator_hours", body.budgets.operator_hours),
                    ("tokens", Decimal(body.budgets.tokens)),
                ):
                    session.add(
                        BudgetAccount(
                            venture_id=venture.id,
                            kind=kind,
                            cap_amount=amount,
                            committed_amount=ZERO,
                            reserved_amount=ZERO,
                        )
                    )
                session.add(
                    StageHistory(
                        venture_id=venture.id,
                        from_stage="none",
                        to_stage=VentureStage.idea.value,
                        reason="registered",
                        actor="operator",
                    )
                )
                await session.flush()
                view = _venture_view(venture)
        return view

    async def list_ventures(self) -> list[dict[str, Any]]:
        async with self.rt.session_factory() as session:
            rows = (await session.execute(select(Venture).order_by(Venture.created_at))).scalars()
            return [_venture_view(row) for row in rows]

    async def get_venture(self, venture_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            venture = await _require_venture(session, venture_id)
            return _venture_view(venture)

    async def transition(self, venture_id: UUID, body: StageTransitionIn) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = await _require_venture(session, venture_id)
                allowed = LEGAL_STAGE_TRANSITIONS[venture.stage]
                if body.to_stage.value not in allowed:
                    raise DomainError(
                        "ILLEGAL_STAGE_TRANSITION",
                        f"cannot move {venture.stage} to {body.to_stage.value}",
                        status=422,
                        details={
                            "from": venture.stage,
                            "to": body.to_stage.value,
                            "allowed": sorted(allowed),
                        },
                    )
                if not body.operator_confirmed:
                    raise DomainError(
                        "OPERATOR_CONFIRMATION_REQUIRED",
                        "stage transitions require an explicit operator confirmation",
                        status=409,
                    )
                previous = venture.stage
                venture.stage = body.to_stage.value
                venture.status = "terminal" if body.to_stage.value in TERMINAL_STAGES else "active"
                venture.updated_at = utcnow()
                session.add(
                    StageHistory(
                        venture_id=venture.id,
                        from_stage=previous,
                        to_stage=body.to_stage.value,
                        reason=body.reason,
                        actor="operator",
                    )
                )
                view = _venture_view(venture)
        return view

    async def add_kill_criterion(self, venture_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
        threshold = body.get("threshold")
        measurement = body.get("measurement") or {}
        deadline = body.get("deadline")
        owner = body.get("owner_role")
        if not isinstance(threshold, str) or not threshold.strip():
            raise DomainError("KILL_CRITERION_INVALID", "threshold is required", status=422)
        if not isinstance(measurement, dict):
            raise DomainError("KILL_CRITERION_INVALID", "measurement is required", status=422)
        method = measurement.get("method")
        selector = measurement.get("ledger_selector")
        if (
            not isinstance(method, str)
            or not method.strip()
            or not isinstance(selector, str)
            or not selector.strip()
        ):
            raise DomainError(
                "KILL_CRITERION_INVALID",
                "measurement.method and measurement.ledger_selector are required",
                status=422,
            )
        if not isinstance(deadline, datetime):
            raise DomainError("KILL_CRITERION_INVALID", "deadline is required", status=422)
        if deadline.tzinfo is None or deadline.tzinfo.utcoffset(deadline) is None:
            raise DomainError(
                "KILL_CRITERION_INVALID", "deadline must be timezone-aware", status=422
            )
        if owner == "builder":
            raise DomainError(
                "KILL_CRITERION_INVALID",
                "owner_role must not be builder",
                status=422,
                details={"owner_role": owner},
            )
        if owner not in {"verifier", "data_layer", "operator"}:
            raise DomainError(
                "KILL_CRITERION_INVALID", "owner_role is not a measurement owner", status=422
            )
        async with self.rt.session_factory() as session:
            async with session.begin():
                await _require_venture(session, venture_id)
                row = KillCriterion(
                    venture_id=venture_id,
                    threshold=threshold.strip(),
                    measurement_method=method.strip(),
                    ledger_selector=selector.strip(),
                    deadline=deadline,
                    owner_role=str(owner),
                    status="active",
                )
                session.add(row)
                await session.flush()
                view = _kill_view(row)
        return view

    async def add_claim(self, venture_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
        _require_provenance(body, kind="claim")
        stakes = str(body.get("stakes") or "normal")
        if stakes not in {"normal", "high"}:
            raise DomainError("CLAIM_INVALID", "stakes must be normal or high", status=422)
        sources = int(body.get("independent_source_count") or 1)
        attestation = bool(body.get("human_attestation") or False)
        if stakes == "high" and sources < 2 and not attestation:
            raise DomainError(
                "CLAIM_INVALID",
                "high-stakes claims need two independent sources or a human attestation",
                status=422,
            )
        statement = body.get("statement")
        if not isinstance(statement, str) or not statement.strip():
            raise DomainError("CLAIM_INVALID", "statement is required", status=422)
        async with self.rt.session_factory() as session:
            async with session.begin():
                await _require_venture(session, venture_id)
                row = Claim(
                    venture_id=venture_id,
                    statement=statement.strip(),
                    source=str(body["source"]).strip(),
                    fetched_at=body["fetched_at"],
                    method=str(body["method"]).strip(),
                    confidence=Decimal(str(body["confidence"])),
                    stakes=stakes,
                    human_attestation=attestation,
                    independent_source_count=sources,
                )
                session.add(row)
                await session.flush()
                view = {"id": str(row.id), "statement": row.statement}
        return view

    async def add_ledger_entry(self, venture_id: UUID, body: dict[str, Any]) -> dict[str, Any]:
        _require_provenance(body, kind="ledger")
        metric = body.get("metric")
        unit = body.get("unit")
        if "value" not in body or body.get("value") is None:
            raise DomainError("LEDGER_INVALID", "value is required", status=422)
        if (
            not isinstance(metric, str)
            or not metric.strip()
            or not isinstance(unit, str)
            or not unit.strip()
        ):
            raise DomainError("LEDGER_INVALID", "metric and unit are required", status=422)
        async with self.rt.session_factory() as session:
            async with session.begin():
                await _require_venture(session, venture_id)
                row = LedgerEntry(
                    venture_id=venture_id,
                    metric=metric.strip(),
                    value=Decimal(str(body["value"])),
                    unit=unit.strip(),
                    source=str(body["source"]).strip(),
                    fetched_at=body["fetched_at"],
                    method=str(body["method"]).strip(),
                    confidence=Decimal(str(body["confidence"])),
                )
                session.add(row)
                await session.flush()
                view = {"id": str(row.id), "metric": row.metric}
        return view

    async def feasible_set(self, venture_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            venture = await _require_venture(session, venture_id)
            feasible = await load_feasible_set(session, venture.id, venture.stage, venture.bucket)
        return feasible.model_dump(mode="json")

    async def create_work_item(self, venture_id: UUID, body: WorkItemCreate) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                venture = await _require_venture(session, venture_id)
                if body.idempotency_key:
                    existing = (
                        await session.execute(
                            select(WorkItem).where(WorkItem.idempotency_key == body.idempotency_key)
                        )
                    ).scalar_one_or_none()
                    if existing is not None:
                        return await _work_view(session, existing)
                account = await lock_account(session, venture.id, "usd")
                left = remaining_of(account)
                if body.estimated_usd > left:
                    raise BudgetExceeded(
                        "work item estimate exceeds remaining budget",
                        details={
                            "requested": str(body.estimated_usd),
                            "remaining": str(left),
                            "kind": "usd",
                        },
                    )
                feasible = await load_feasible_set(
                    session, venture.id, venture.stage, venture.bucket
                )
                if body.estimated_usd > feasible.effective_remaining_usd:
                    raise BudgetExceeded(
                        "work item estimate exceeds the feasible set",
                        details={
                            "requested": str(body.estimated_usd),
                            "effective_remaining_usd": str(feasible.effective_remaining_usd),
                        },
                    )
                work_id = uuid4()
                idem = body.idempotency_key or f"work:{work_id}"
                deadline = body.deadline or (datetime.now(UTC) + timedelta(days=7))
                if deadline.tzinfo is None:
                    raise DomainError(
                        "VALIDATION_ERROR", "deadline must be timezone-aware", status=422
                    )
                force_invalid = bool(body.force_invalid_handoff) and not self.rt.settings.is_prod
                work = WorkItem(
                    id=work_id,
                    venture_id=venture.id,
                    status="queued",
                    objective=body.objective.strip(),
                    estimated_usd=body.estimated_usd,
                    estimated_tokens=body.estimated_tokens,
                    estimated_hours=body.estimated_hours,
                    needs_research=body.needs_research,
                    proposed_action=body.proposed_action,
                    action_args=dict(body.action_args),
                    public_acceptance_criteria=list(body.public_acceptance_criteria),
                    idempotency_key=idem,
                    thread_id=f"work:{work_id}",
                    parent_thread_id=f"venture:{venture.id}",
                    force_invalid_handoff=force_invalid,
                    verifier_should_fail_times=body.verifier_should_fail_times,
                    max_rev=body.max_rev,
                    deadline=deadline,
                )
                session.add(work)
                await session.flush()
                await reserve(
                    session,
                    venture_id=venture.id,
                    kind="usd",
                    amount=body.estimated_usd,
                    idempotency_key=f"work:{work.id}:estimate:usd",
                    work_item_id=work.id,
                    actor="control_plane",
                )
                session.add(
                    Job(work_item_id=work.id, status="queued", idempotency_key=f"job:{work.id}")
                )
                session.add(
                    HiddenRubric(
                        work_item_id=work.id, body=body.hidden_rubric or DEFAULT_HIDDEN_RUBRIC
                    )
                )
                view = await _work_view(session, work)
        if self.rt.settings.run_inline:
            await start_work_item(self.rt, work_id)
            async with self.rt.session_factory() as session:
                work = await session.get(WorkItem, work_id)
                if work is None:
                    raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
                view = await _work_view(session, work)
        return view

    async def get_work_item(self, work_item_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            work = await session.get(WorkItem, work_item_id)
            if work is None:
                raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
            return await _work_view(session, work)

    async def acknowledge(self, work_item_id: UUID) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                work = await session.get(WorkItem, work_item_id)
                if work is None:
                    raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
                receipt = (
                    await session.execute(
                        select(CompletionReceipt).where(CompletionReceipt.work_item_id == work.id)
                    )
                ).scalar_one_or_none()
                if receipt is None:
                    raise DomainError(
                        "RECEIPT_MISSING", "completion receipt has not been written", status=409
                    )
                if receipt.acknowledged_at is None:
                    receipt.acknowledged_at = utcnow()
                    work.status = "done"
                    work.updated_at = utcnow()
                    from aipos.ledger.orm import BudgetReservation

                    hold = (
                        await session.execute(
                            select(BudgetReservation).where(
                                BudgetReservation.idempotency_key == f"work:{work.id}:estimate:usd"
                            )
                        )
                    ).scalar_one_or_none()
                    if hold is not None and hold.status == "reserved":
                        await commit_reservation(
                            session,
                            idempotency_key=hold.idempotency_key,
                            actor="operator",
                            actual=hold.consumed_amount,
                        )
                view = await _work_view(session, work)
        return view

    async def replan(self, work_item_id: UUID) -> dict[str, Any]:
        """Refuse to treat in-flight or finished work as free capacity."""
        async with self.rt.session_factory() as session:
            work = await session.get(WorkItem, work_item_id)
            if work is None:
                raise DomainError("WORK_ITEM_MISSING", "work item not found", status=404)
            receipt = (
                await session.execute(
                    select(CompletionReceipt).where(CompletionReceipt.work_item_id == work.id)
                )
            ).scalar_one_or_none()
            if work.status == "done" or (
                receipt is not None and receipt.acknowledged_at is not None
            ):
                raise DomainError(
                    "ALREADY_DONE",
                    "acknowledged work is done and is not fresh capacity",
                    status=409,
                )
            if work.status == "completing" or (
                receipt is not None and receipt.acknowledged_at is None
            ):
                raise DomainError(
                    "ACK_REQUIRED",
                    "cannot replan unacknowledged completion as fresh capacity",
                    status=409,
                    details={"status": work.status},
                )
            raise DomainError(
                "NOT_REPLANABLE",
                "only a not-yet-started item could be replanned, and this one is already in flight",
                status=409,
                details={"status": work.status},
            )

    async def list_approvals(self) -> list[dict[str, Any]]:
        async with self.rt.session_factory() as session:
            requests = list(
                (
                    await session.execute(
                        select(ApprovalRequest).order_by(ApprovalRequest.created_at)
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
                views.append(
                    {
                        "id": str(request.id),
                        "work_item_id": str(request.work_item_id),
                        "venture_id": str(request.venture_id),
                        "action_class": request.action_class,
                        "args": request.args,
                        "status": status,
                        "idempotency_key": request.idempotency_key,
                        "timeout_at": request.timeout_at.isoformat(),
                    }
                )
        return views

    async def decide(
        self, approval_id: UUID, decision: str, args: dict[str, Any] | None, reason: str | None
    ) -> dict[str, Any]:
        if decision not in {"approve", "edit", "reject"}:
            raise DomainError(
                "APPROVAL_DECISION", "decision must be approve, edit, or reject", status=422
            )
        async with self.rt.session_factory() as session:
            request = await session.get(ApprovalRequest, approval_id)
            if request is None:
                raise DomainError("APPROVAL_MISSING", "approval not found", status=404)
            existing = (
                await session.execute(
                    select(ApprovalDecision).where(ApprovalDecision.request_id == request.id)
                )
            ).scalar_one_or_none()
            if existing is not None:
                raise DomainError("APPROVAL_DECIDED", "approval already has a decision", status=409)
            if request.timeout_at <= datetime.now(UTC):
                raise DomainError(
                    "APPROVAL_HOLD",
                    "approval timed out to hold and was not auto-approved",
                    status=409,
                )
            work_item_id = request.work_item_id
        status = await resume_work_item(
            self.rt,
            work_item_id,
            {"decision": decision, "args": args, "reason": reason},
        )
        return {"work_item_id": str(work_item_id), "status": status, "decision": decision}

    async def weekly_plan(
        self, proposals: list[Proposal], operator_hours: Decimal
    ) -> dict[str, Any]:
        async with self.rt.session_factory() as session:
            async with session.begin():
                ventures = list((await session.execute(select(Venture))).scalars())
                sets = {}
                for venture in ventures:
                    feasible = await load_feasible_set(
                        session, venture.id, venture.stage, venture.bucket
                    )
                    await persist_snapshot(session, feasible)
                    sets[venture.id] = feasible
                plan = allocate_week(proposals, sets, operator_hours=operator_hours)
        return {
            "feasible_sets": [item.model_dump(mode="json") for item in sets.values()],
            "plan": [item.model_dump(mode="json") for item in plan],
        }

    async def expire_approvals(self) -> int:
        """Timeouts become hold. They never become approve."""
        now = datetime.now(UTC)
        changed = 0
        async with self.rt.session_factory() as session:
            async with session.begin():
                requests = list((await session.execute(select(ApprovalRequest))).scalars())
                decided = {
                    row.request_id
                    for row in (await session.execute(select(ApprovalDecision))).scalars()
                }
                for request in requests:
                    if request.id in decided or request.timeout_at > now:
                        continue
                    session.add(
                        ApprovalDecision(
                            request_id=request.id,
                            decision="hold",
                            edited_args=None,
                            reason="timeout",
                        )
                    )
                    changed += 1
        return changed


def _require_provenance(body: dict[str, Any], *, kind: str) -> None:
    code = "CLAIM_INVALID" if kind == "claim" else "LEDGER_INVALID"
    for field in ("source", "fetched_at", "method", "confidence"):
        if body.get(field) is None or body.get(field) == "":
            raise DomainError(code, f"{field} is required", status=422, details={"field": field})
    fetched = body["fetched_at"]
    if not isinstance(fetched, datetime) or fetched.tzinfo is None:
        raise DomainError(code, "fetched_at must be a timezone-aware datetime", status=422)


async def _require_venture(session: AsyncSession, venture_id: UUID) -> Venture:
    venture = await session.get(Venture, venture_id)
    if venture is None:
        raise DomainError("VENTURE_MISSING", "venture not found", status=404)
    return venture


def _venture_view(venture: Venture) -> dict[str, Any]:
    return {
        "id": str(venture.id),
        "name": venture.name,
        "venture_type": venture.venture_type,
        "bucket": venture.bucket,
        "stage": venture.stage,
        "status": venture.status,
        "thesis": venture.thesis,
        "parent_thread_id": f"venture:{venture.id}",
    }


def _kill_view(row: KillCriterion) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "venture_id": str(row.venture_id),
        "threshold": row.threshold,
        "measurement": {"method": row.measurement_method, "ledger_selector": row.ledger_selector},
        "deadline": row.deadline.isoformat(),
        "owner_role": row.owner_role,
        "status": row.status,
        "registered_at": row.registered_at.isoformat() if row.registered_at else None,
    }


async def _work_view(session: AsyncSession, work: WorkItem) -> dict[str, Any]:
    receipt = (
        await session.execute(
            select(CompletionReceipt).where(CompletionReceipt.work_item_id == work.id)
        )
    ).scalar_one_or_none()
    return {
        "id": str(work.id),
        "venture_id": str(work.venture_id),
        "status": work.status,
        "objective": work.objective,
        "thread_id": work.thread_id,
        "parent_thread_id": work.parent_thread_id,
        "idempotency_key": work.idempotency_key,
        "proposed_action": work.proposed_action,
        "receipt_acknowledged": bool(receipt and receipt.acknowledged_at),
        "trace_id": work.trace_id,
    }
