"""Sample portfolio for the local console. Off unless AIPOS_SEED_DEMO=1.

Idempotent. The live approval is a real LangGraph interrupt, not a painted row.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.ledger.orm import (
    AgentRun,
    ApprovalDecision,
    ApprovalRequest,
    AuditEvent,
    BudgetAccount,
    CompletionReceipt,
    CostEvent,
    HandoffEvent,
    KillCriterion,
    LedgerEntry,
    SharedMemoryItem,
    Venture,
    WorkItem,
    utcnow,
)
from aipos.ledger.seed import OPERATOR_ID
from aipos.portfolio import Portfolio
from aipos.runtime import AppRuntime
from contracts.work import WorkItemCreate

NORTHLINE = UUID("00000000-0000-4000-8000-000000000101")
LEDGERBOARD = UUID("00000000-0000-4000-8000-000000000102")
PAPERDESK = UUID("00000000-0000-4000-8000-000000000103")
FIELDNOTES = UUID("00000000-0000-4000-8000-000000000104")
WORK_FAILED = UUID("00000000-0000-4000-8000-000000000201")
WORK_COMPLETING = UUID("00000000-0000-4000-8000-000000000202")
DEMO_SEND_KEY = "demo:ledgerboard:pilot-email"


async def seed_demo(runtime: AppRuntime) -> None:
    async with runtime.session_factory() as session:
        async with session.begin():
            if await session.get(Venture, NORTHLINE) is None:
                await _insert_portfolio(session)
    await _ensure_live_approval(runtime)


async def _ensure_live_approval(runtime: AppRuntime) -> None:
    async with runtime.session_factory() as session:
        pending = (
            await session.execute(
                select(ApprovalRequest.id)
                .outerjoin(ApprovalDecision, ApprovalDecision.request_id == ApprovalRequest.id)
                .where(
                    ApprovalRequest.venture_id == LEDGERBOARD,
                    ApprovalRequest.action_class == "send_external_message",
                    ApprovalDecision.id.is_(None),
                )
            )
        ).first()
    if pending is not None:
        return
    await Portfolio(runtime).create_work_item(
        LEDGERBOARD,
        WorkItemCreate(
            objective="Send the pilot follow-up to the design partner",
            estimated_usd=Decimal("1"),
            estimated_tokens=400,
            estimated_hours=Decimal("0.5"),
            public_acceptance_criteria=["message cites the ledger, no recalled numbers"],
            proposed_action="send_external_message",
            action_args={
                "to": "ada@northline.example",
                "body": "Pilot check-in for week three.",
                "usd": "0",
            },
            idempotency_key=f"{DEMO_SEND_KEY}:{uuid4()}",
        ),
    )


async def _insert_portfolio(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    specs = [
        {
            "id": NORTHLINE,
            "name": "Northline Consulting",
            "venture_type": "consulting",
            "bucket": "cashflow",
            "stage": "validate",
            "status": "active",
            "priority": 80,
            "thesis": "Productized operator diagnostic sold as a two-week engagement.",
            "usd": ("40", "6", "4"),
            "hours": ("12", "3", "1"),
        },
        {
            "id": LEDGERBOARD,
            "name": "Ledgerboard",
            "venture_type": "saas",
            "bucket": "core",
            "stage": "build",
            "status": "active",
            "priority": 90,
            "thesis": "Shared ledger for a studio's micro-ventures, with kill dates on the board.",
            "usd": ("80", "12", "8"),
            "hours": ("20", "6", "2"),
        },
        {
            "id": PAPERDESK,
            "name": "Paper Desk",
            "venture_type": "trading_experiment",
            "bucket": "experiment",
            "stage": "idea",
            "status": "hold",
            "priority": 20,
            "thesis": "Paper-only options journal. No live orders. Pause until the measurement is clean.",
            "usd": ("15", "1", "0"),
            "hours": ("4", "0.5", "0"),
        },
        {
            "id": FIELDNOTES,
            "name": "Field Notes",
            "venture_type": "education",
            "bucket": "option",
            "stage": "scale",
            "status": "active",
            "priority": 50,
            "thesis": "A short course on stage gates for people running more than one small product.",
            "usd": ("120", "40", "10"),
            "hours": ("8", "5", "0"),
        },
    ]
    for spec in specs:
        session.add(
            Venture(
                id=spec["id"],
                name=str(spec["name"]),
                venture_type=str(spec["venture_type"]),
                bucket=str(spec["bucket"]),
                stage=str(spec["stage"]),
                status=str(spec["status"]),
                priority=int(spec["priority"]),
                thesis=str(spec["thesis"]),
                operator_id=OPERATOR_ID,
            )
        )
    await session.flush()
    for spec in specs:
        usd_cap, usd_committed, usd_reserved = spec["usd"]
        hour_cap, hour_committed, hour_reserved = spec["hours"]
        pairs = (
            ("usd", usd_cap, usd_committed, usd_reserved),
            ("operator_hours", hour_cap, hour_committed, hour_reserved),
            ("cash_cents", "0", "0", "0"),
            ("tokens", "200000", "0", "0"),
        )
        for kind, cap, committed, reserved in pairs:
            session.add(
                BudgetAccount(
                    venture_id=spec["id"],
                    kind=kind,
                    cap_amount=Decimal(str(cap)),
                    committed_amount=Decimal(str(committed)),
                    reserved_amount=Decimal(str(reserved)),
                )
            )
    await session.flush()
    session.add(
        KillCriterion(
            venture_id=NORTHLINE,
            threshold="2 paid pilots",
            measurement_method="count",
            ledger_selector="metrics.paid_pilots",
            deadline=now + timedelta(days=6),
            owner_role="verifier",
        )
    )
    session.add(
        KillCriterion(
            venture_id=LEDGERBOARD,
            threshold="8 weekly active studios",
            measurement_method="count",
            ledger_selector="metrics.weekly_active_studios",
            deadline=now + timedelta(days=40),
            owner_role="data_layer",
        )
    )
    session.add(
        KillCriterion(
            venture_id=PAPERDESK,
            threshold="journal used 10 sessions without a manual tally",
            measurement_method="count",
            ledger_selector="metrics.journal_sessions",
            deadline=now + timedelta(days=18),
            owner_role="operator",
        )
    )
    session.add(
        KillCriterion(
            venture_id=FIELDNOTES,
            threshold="40 paid seats and payback under 60 days",
            measurement_method="threshold",
            ledger_selector="metrics.paid_seats",
            deadline=now + timedelta(days=75),
            owner_role="verifier",
        )
    )
    _ledger(
        session,
        NORTHLINE,
        "paid_pilots",
        "1",
        "count",
        "crm export",
        "operator_export",
        now - timedelta(days=2),
        "0.9",
    )
    _ledger(
        session,
        LEDGERBOARD,
        "weekly_active_studios",
        "3",
        "count",
        "product database",
        "sql_count",
        now - timedelta(days=1),
        "0.95",
    )
    _ledger(
        session,
        PAPERDESK,
        "journal_sessions",
        "2",
        "count",
        "notebook 2026-10",
        "manual_tally",
        now - timedelta(days=45),
        "0.4",
    )
    _ledger(
        session,
        FIELDNOTES,
        "paid_seats",
        "22",
        "count",
        "stripe export",
        "billing_export",
        now - timedelta(days=3),
        "0.98",
    )
    session.add(
        SharedMemoryItem(
            venture_id=NORTHLINE,
            kind="directive",
            body={
                "text": "Talk to two operators who already pay a bookkeeper before writing another page.",
                "actor": "operator",
            },
        )
    )
    session.add(
        WorkItem(
            id=WORK_FAILED,
            venture_id=PAPERDESK,
            status="failed",
            objective="Draft the paper-trading measurement plan",
            estimated_usd=Decimal("0.50"),
            estimated_tokens=200,
            estimated_hours=Decimal("1"),
            needs_research=False,
            proposed_action="none",
            action_args={},
            public_acceptance_criteria=["names the ledger selector"],
            idempotency_key="demo:paperdesk:failed-plan",
            thread_id=f"work:{WORK_FAILED}",
            parent_thread_id=f"venture:{PAPERDESK}",
            deadline=now + timedelta(days=3),
            trace_id="demotracepaperdeskfailed0001",
        )
    )
    session.add(
        WorkItem(
            id=WORK_COMPLETING,
            venture_id=FIELDNOTES,
            status="completing",
            objective="Write the stage-gate lesson outline",
            estimated_usd=Decimal("1"),
            estimated_tokens=500,
            estimated_hours=Decimal("2"),
            needs_research=False,
            proposed_action="none",
            action_args={},
            public_acceptance_criteria=["lists assumptions"],
            idempotency_key="demo:fieldnotes:outline",
            thread_id=f"work:{WORK_COMPLETING}",
            parent_thread_id=f"venture:{FIELDNOTES}",
            deadline=now + timedelta(days=10),
            trace_id="demotracefieldnotesoutline01",
        )
    )
    await session.flush()
    session.add(
        CompletionReceipt(
            work_item_id=WORK_COMPLETING,
            idempotency_key="receipt:demo:fieldnotes:outline",
            artifact_ids=[],
            claim_ids=[],
            cost_actuals={
                "input_tokens": 120,
                "output_tokens": 80,
                "usd": "0.000280",
                "operator_hours": "0",
                "cash_cents": 0,
            },
            verifier_pass=True,
            schema_version=1,
            acknowledged_at=None,
        )
    )
    session.add(
        HandoffEvent(
            name="handoff.control_plane.builder",
            venture_id=FIELDNOTES,
            work_item_id=WORK_COMPLETING,
            from_agent="control_plane",
            to_agent="builder",
            status="accepted",
            sent_hash="demo-sent",
            received_hash="demo-received",
            sent_payload={"context": {"objective": "outline"}},
            received_payload={"context": {"objective": "outline"}},
            diff=[],
            trace_id="demotracefieldnotesoutline01",
        )
    )
    session.add(
        AgentRun(
            work_item_id=WORK_COMPLETING,
            venture_id=FIELDNOTES,
            agent_name="verifier",
            agent_version="1",
            prompt_sha256="demo",
            input_messages=[{"role": "system", "content": "refute this"}],
            output={"pass": True, "brief": "refute this"},
            trace_id="demotracefieldnotesoutline01",
        )
    )
    session.add(
        AgentRun(
            work_item_id=WORK_FAILED,
            venture_id=PAPERDESK,
            agent_name="builder",
            agent_version="1",
            prompt_sha256="demo",
            input_messages=[{"role": "system", "content": "draft"}],
            output={"artifact": "incomplete", "assumptions": []},
            trace_id="demotracepaperdeskfailed0001",
        )
    )
    session.add(
        CostEvent(
            venture_id=LEDGERBOARD,
            work_item_id=None,
            model="fake-small",
            price_version=1,
            input_tokens=120,
            output_tokens=80,
            usd=Decimal("0.000280"),
        )
    )
    session.add(
        CostEvent(
            venture_id=FIELDNOTES,
            work_item_id=WORK_COMPLETING,
            model="fake-small",
            price_version=1,
            input_tokens=90,
            output_tokens=40,
            usd=Decimal("0.000170"),
        )
    )
    session.add(
        CostEvent(
            venture_id=NORTHLINE,
            work_item_id=None,
            model="fake-medium",
            price_version=1,
            input_tokens=200,
            output_tokens=60,
            usd=Decimal("0.003200"),
        )
    )
    session.add(
        AuditEvent(
            kind="deny",
            actor="research",
            venture_id=PAPERDESK,
            payload={"tool": "spend_cash", "reason": "not_allow_listed"},
            created_at=utcnow(),
        )
    )
    session.add(
        AuditEvent(
            kind="allow",
            actor="operator",
            venture_id=PAPERDESK,
            payload={
                "tool": "set_unit_status",
                "status": "hold",
                "note": "paused until the journal tally is fresh",
            },
            created_at=utcnow(),
        )
    )


def _ledger(
    session: AsyncSession,
    venture_id: UUID,
    metric: str,
    value: str,
    unit: str,
    source: str,
    method: str,
    fetched_at: datetime,
    confidence: str,
) -> None:
    session.add(
        LedgerEntry(
            venture_id=venture_id,
            metric=metric,
            value=Decimal(value),
            unit=unit,
            source=source,
            fetched_at=fetched_at,
            method=method,
            confidence=Decimal(confidence),
        )
    )
