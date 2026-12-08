"""Daily and weekly loops. Inactive units are never selected. Nothing is spent here."""

from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from aipos.autonomy.evaluate import evaluate_criteria
from aipos.connectors.persist import ingest_venture
from aipos.errors import DomainError
from aipos.ledger.orm import BudgetAccount, KillCriterion, LedgerEntry, ScheduleRun, Venture
from aipos.notify.dispatcher import Notifier
from aipos.runtime import AppRuntime

ZERO = Decimal("0")


def period_key(cadence: str, now: datetime) -> str:
    if cadence == "weekly":
        year, week, _day = now.isocalendar()
        return f"{year}-W{week:02d}"
    return now.date().isoformat()


async def run_due(runtime: AppRuntime, *, now: datetime | None = None) -> list[dict[str, Any]]:
    clock = now or datetime.now(UTC)
    async with runtime.session_factory() as session:
        rows = (
            await session.execute(
                select(Venture.id, Venture.cadence).where(
                    Venture.status == "active",
                    Venture.cadence.in_(("daily", "weekly")),
                )
            )
        ).all()
    reports: list[dict[str, Any]] = []
    for venture_id, cadence in rows:
        report = await _operating_loop(
            runtime, venture_id, str(cadence), period_key(str(cadence), clock)
        )
        if report is not None:
            reports.append(report)
        allocation = await _allocation(runtime, venture_id, period_key("weekly", clock))
        if allocation is not None:
            reports.append(allocation)
    return reports


async def trigger_schedule(
    runtime: AppRuntime, kind: str, *, now: datetime | None = None
) -> dict[str, Any]:
    """HTTP entry for an external cron. Duplicate period keys are skipped, not rerun."""
    if kind not in {"daily", "weekly"}:
        raise DomainError("VALIDATION_ERROR", "schedule kind must be daily or weekly", status=422)
    clock = now or datetime.now(UTC)
    if kind == "daily":
        ran, skipped = await _run_cadences(runtime, clock, ("daily",))
        period = period_key("daily", clock)
    else:
        operated, skipped_ops = await _run_cadences(runtime, clock, ("weekly",))
        allocated, skipped_alloc = await _run_allocations(runtime, clock)
        ran = operated + allocated
        skipped = skipped_ops + skipped_alloc
        period = period_key("weekly", clock)
    return {"kind": kind, "period": period, "ran": ran, "skipped": skipped}


async def _active(runtime: AppRuntime, cadences: tuple[str, ...]) -> list[tuple[Any, str]]:
    async with runtime.session_factory() as session:
        rows = (
            await session.execute(
                select(Venture.id, Venture.cadence).where(
                    Venture.status == "active",
                    Venture.cadence.in_(cadences),
                )
            )
        ).all()
    return [(row[0], str(row[1])) for row in rows]


async def _run_cadences(
    runtime: AppRuntime, clock: datetime, cadences: tuple[str, ...]
) -> tuple[list[dict[str, Any]], int]:
    selected = await _active(runtime, cadences)
    ran: list[dict[str, Any]] = []
    for venture_id, cadence in selected:
        report = await _operating_loop(runtime, venture_id, cadence, period_key(cadence, clock))
        if report is not None:
            ran.append(report)
    return ran, len(selected) - len(ran)


async def _run_allocations(
    runtime: AppRuntime, clock: datetime
) -> tuple[list[dict[str, Any]], int]:
    selected = await _active(runtime, ("daily", "weekly"))
    period = period_key("weekly", clock)
    ran: list[dict[str, Any]] = []
    for venture_id, _cadence in selected:
        report = await _allocation(runtime, venture_id, period)
        if report is not None:
            ran.append(report)
    return ran, len(selected) - len(ran)


async def _operating_loop(
    runtime: AppRuntime, venture_id: UUID, cadence: str, period: str
) -> dict[str, Any] | None:
    async with runtime.session_factory() as session:
        async with session.begin():
            if not await _claim(session, venture_id, cadence, period):
                return None
            venture = await session.get(Venture, venture_id)
            if venture is None or venture.status != "active" or venture.cadence != cadence:
                return None
            connector_reports = await ingest_venture(session, venture, runtime.settings)
            criteria = list(
                (
                    await session.execute(
                        select(KillCriterion).where(KillCriterion.venture_id == venture.id)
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
            evaluation = evaluate_criteria(criteria, metrics)
            triggered = [item for item in evaluation if item.status == "triggered"]
            detail = {
                "connectors": connector_reports,
                "evaluation": [asdict(item) for item in evaluation],
                "notification": "not_connected",
            }
            row = await _schedule_row(session, venture_id, cadence, period)
            if row is not None:
                row.status = "ok"
                row.detail = detail
            slug = venture.slug
            stage = venture.stage
            name = venture.name
    if triggered and stage not in {"kill", "archived", "spinout"}:
        await _propose_kill(runtime, venture_id, triggered[0].criterion_id, period)
    notifier = _notifier(runtime)
    note = await notifier.send(
        "schedule",
        f"{name}: {cadence} loop {period}; triggered={len(triggered)}",
    )
    if note != "not_connected":
        async with runtime.session_factory() as session:
            async with session.begin():
                row = await _schedule_row(session, venture_id, cadence, period)
                if row is not None:
                    body = dict(row.detail or {})
                    body["notification"] = note
                    row.detail = body
    return {"venture_id": str(venture_id), "slug": slug, "loop": cadence, "period": period}


async def _allocation(runtime: AppRuntime, venture_id: UUID, period: str) -> dict[str, Any] | None:
    """Record remaining cash. Does not move money or open a model call."""
    async with runtime.session_factory() as session:
        async with session.begin():
            if not await _claim(session, venture_id, "allocation", period):
                return None
            accounts = list(
                (
                    await session.execute(
                        select(BudgetAccount).where(BudgetAccount.venture_id == venture_id)
                    )
                ).scalars()
            )
            remaining = {
                row.kind: str(
                    Decimal(row.cap_amount)
                    - Decimal(row.committed_amount)
                    - Decimal(row.reserved_amount)
                )
                for row in accounts
            }
            row = await _schedule_row(session, venture_id, "allocation", period)
            if row is not None:
                row.status = "ok"
                row.detail = {"remaining": remaining, "changed_budgets": False}
    return {"venture_id": str(venture_id), "loop": "allocation", "period": period}


async def _claim(session: Any, venture_id: UUID, loop_name: str, period: str) -> bool:
    try:
        async with session.begin_nested():
            session.add(
                ScheduleRun(
                    venture_id=venture_id,
                    loop_name=loop_name,
                    period_key=period,
                    status="started",
                    detail={},
                )
            )
            await session.flush()
    except IntegrityError:
        return False
    return True


async def _schedule_row(
    session: Any, venture_id: UUID, loop_name: str, period: str
) -> ScheduleRun | None:
    return (
        await session.execute(
            select(ScheduleRun).where(
                ScheduleRun.venture_id == venture_id,
                ScheduleRun.loop_name == loop_name,
                ScheduleRun.period_key == period,
            )
        )
    ).scalar_one_or_none()


async def _propose_kill(
    runtime: AppRuntime, venture_id: UUID, criterion_id: str, period: str
) -> None:
    from aipos.portfolio import Portfolio
    from contracts.work import WorkItemCreate

    try:
        await Portfolio(runtime).create_work_item(
            venture_id,
            WorkItemCreate(
                objective=f"Kill criterion {criterion_id} is past its date and not met.",
                estimated_usd=ZERO,
                estimated_tokens=0,
                public_acceptance_criteria=["operator decides the pre-registered kill"],
                proposed_action="kill_venture",
                action_args={
                    "reason": "scheduled evaluation",
                    "usd": "0",
                    "criterion_id": criterion_id,
                },
                idempotency_key=f"kill:{criterion_id}:{period}",
            ),
        )
    except DomainError:
        return


def _notifier(runtime: AppRuntime) -> Notifier:
    settings = runtime.settings
    return Notifier(
        slack_webhook=settings.slack_webhook,
        email_to=settings.alert_email,
        smtp_host=settings.smtp_host,
    )
