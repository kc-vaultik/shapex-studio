"""Relational system of record. Claims, approvals, cost events, receipts, and audits are insert-only."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:

    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


def _uuid() -> Mapped[UUID]:
    return mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)


class Operator(Base):
    __tablename__ = "operators"

    id: Mapped[UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class StrategicBucket(Base):
    __tablename__ = "strategic_buckets"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    weekly_usd_cap: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Venture(Base):
    __tablename__ = "ventures"

    id: Mapped[UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    venture_type: Mapped[str] = mapped_column(String(64), nullable=False)
    bucket: Mapped[str | None] = mapped_column(ForeignKey("strategic_buckets.name"), nullable=True)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="idea")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    thesis: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    slug: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    cadence: Mapped[str] = mapped_column(
        String(16), nullable=False, default="off", server_default="off"
    )
    llm_cost_cap_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 6), nullable=True)
    connector_config: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    discovery: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    operator_id: Mapped[UUID] = mapped_column(ForeignKey("operators.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class StageHistory(Base):
    __tablename__ = "stage_history"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    from_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    to_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class KillCriterion(Base):
    __tablename__ = "kill_criteria"
    __table_args__ = (
        CheckConstraint(
            "owner_role IN ('verifier', 'data_layer', 'operator')", name="ck_kill_owner_role"
        ),
        CheckConstraint("length(threshold) > 0", name="ck_kill_threshold"),
        CheckConstraint("length(measurement_method) > 0", name="ck_kill_method"),
        CheckConstraint("length(ledger_selector) > 0", name="ck_kill_selector"),
    )

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    threshold: Mapped[str] = mapped_column(Text, nullable=False)
    measurement_method: Mapped[str] = mapped_column(String(200), nullable=False)
    ledger_selector: Mapped[str] = mapped_column(String(500), nullable=False)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    owner_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (
        CheckConstraint("length(source) > 0", name="ck_ledger_source"),
        CheckConstraint("length(method) > 0", name="ck_ledger_method"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_ledger_confidence"),
    )

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    metric: Mapped[str] = mapped_column(String(200), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method: Mapped[str] = mapped_column(String(200), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint("length(source) > 0", name="ck_claim_source"),
        CheckConstraint("length(method) > 0", name="ck_claim_method"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_claim_confidence"),
    )

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    method: Mapped[str] = mapped_column(String(200), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(6, 5), nullable=False)
    stakes: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    human_attestation: Mapped[bool] = mapped_column(nullable=False, default=False)
    independent_source_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class WorkItem(Base):
    __tablename__ = "work_items"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_work_item_idem"),)

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    estimated_usd: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    estimated_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    estimated_hours: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    needs_research: Mapped[bool] = mapped_column(nullable=False, default=False)
    proposed_action: Mapped[str] = mapped_column(String(64), nullable=False, default="none")
    action_args: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    public_acceptance_criteria: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    thread_id: Mapped[str] = mapped_column(String(80), nullable=False)
    parent_thread_id: Mapped[str] = mapped_column(String(80), nullable=False)
    force_invalid_handoff: Mapped[bool] = mapped_column(nullable=False, default=False)
    verifier_should_fail_times: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_rev: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    run_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class HiddenRubric(Base):
    """Loaded only by the verifier node. Not returned by work-item reads."""

    __tablename__ = "hidden_verifier_rubrics"

    id: Mapped[UUID] = _uuid()
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, unique=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class AgentDefinition(Base):
    __tablename__ = "agent_definitions"

    id: Mapped[UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    model_allowlist: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    tool_allowlist: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    prompt_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[UUID] = _uuid()
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, index=True
    )
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    agent_name: Mapped[str] = mapped_column(String(64), nullable=False)
    agent_version: Mapped[str] = mapped_column(String(32), nullable=False)
    prompt_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    input_messages: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    output: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class CostEvent(Base):
    __tablename__ = "cost_events"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    work_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("work_items.id"), nullable=True, index=True
    )
    agent_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("agent_runs.id"), nullable=True)
    model: Mapped[str] = mapped_column(String(64), nullable=False)
    price_version: Mapped[int] = mapped_column(Integer, nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False)
    usd: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class CompletionReceipt(Base):
    __tablename__ = "completion_receipts"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_receipt_idem"),
        UniqueConstraint("work_item_id", name="uq_receipt_work_item"),
    )

    id: Mapped[UUID] = _uuid()
    work_item_id: Mapped[UUID] = mapped_column(ForeignKey("work_items.id"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    artifact_ids: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    claim_ids: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    cost_actuals: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    verifier_pass: Mapped[bool] = mapped_column(nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BudgetAccount(Base):
    __tablename__ = "budget_accounts"
    __table_args__ = (
        UniqueConstraint("venture_id", "kind", name="uq_budget_account_kind"),
        CheckConstraint("cap_amount >= 0", name="ck_budget_cap"),
        CheckConstraint("committed_amount >= 0", name="ck_budget_committed"),
        CheckConstraint("reserved_amount >= 0", name="ck_budget_reserved"),
    )

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    cap_amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    committed_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    reserved_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )


class BudgetReservation(Base):
    __tablename__ = "budget_reservations"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_reservation_idem"),)

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    work_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("work_items.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6), nullable=False)
    consumed_amount: Mapped[Decimal] = mapped_column(
        Numeric(20, 6), nullable=False, default=Decimal("0")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ModelPrice(Base):
    __tablename__ = "model_prices"
    __table_args__ = (UniqueConstraint("model_name", "version", name="uq_model_price_version"),)

    id: Mapped[UUID] = _uuid()
    model_name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    input_usd_per_token: Mapped[Decimal] = mapped_column(Numeric(20, 10), nullable=False)
    output_usd_per_token: Mapped[Decimal] = mapped_column(Numeric(20, 10), nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[UUID] = _uuid()
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    venture_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True, index=True)
    work_item_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    actor: Mapped[str] = mapped_column(String(200), nullable=False)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_approval_idem"),)

    id: Mapped[UUID] = _uuid()
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, index=True
    )
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    action_class: Mapped[str] = mapped_column(String(64), nullable=False)
    args: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    timeout_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ApprovalDecision(Base):
    """Insert-only. A request is pending until one of these exists. Timeouts record `hold`, never `approve`."""

    __tablename__ = "approval_decisions"
    __table_args__ = (UniqueConstraint("request_id", name="uq_decision_request"),)

    id: Mapped[UUID] = _uuid()
    request_id: Mapped[UUID] = mapped_column(ForeignKey("approval_requests.id"), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    edited_args: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class FeasibleSetSnapshot(Base):
    __tablename__ = "feasible_set_snapshots"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    work_item_id: Mapped[UUID | None] = mapped_column(ForeignKey("work_items.id"), nullable=True)
    body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class HandoffEvent(Base):
    __tablename__ = "handoff_events"

    id: Mapped[UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False)
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, index=True
    )
    from_agent: Mapped[str] = mapped_column(String(64), nullable=False)
    to_agent: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    sent_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    received_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sent_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    received_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)
    diff: Mapped[list[object]] = mapped_column(JSONB, nullable=False)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class Job(Base):
    __tablename__ = "job_queue"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_job_idem"),)

    id: Mapped[UUID] = _uuid()
    work_item_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_items.id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ToolInvocation(Base):
    __tablename__ = "tool_invocations"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_tool_idem"),)

    id: Mapped[UUID] = _uuid()
    idempotency_key: Mapped[str] = mapped_column(String(200), nullable=False)
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False)
    work_item_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("work_items.id"), nullable=True, index=True
    )
    tool_name: Mapped[str] = mapped_column(String(100), nullable=False)
    args: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    result: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class SharedMemoryItem(Base):
    __tablename__ = "shared_memory_items"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ventures.id"), nullable=True, index=True
    )
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class DecisionPacket(Base):
    __tablename__ = "decision_packets"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class PolicyDocument(Base):
    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_policy_version"),)

    id: Mapped[UUID] = _uuid()
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ConnectorRun(Base):
    __tablename__ = "connector_runs"

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID] = mapped_column(ForeignKey("ventures.id"), nullable=False, index=True)
    connector: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fact_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ScheduleRun(Base):
    __tablename__ = "schedule_runs"
    __table_args__ = (
        UniqueConstraint("venture_id", "loop_name", "period_key", name="uq_schedule_period"),
    )

    id: Mapped[UUID] = _uuid()
    venture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ventures.id"), nullable=True, index=True
    )
    loop_name: Mapped[str] = mapped_column(String(32), nullable=False)
    period_key: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    detail: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


Index("ix_audit_kind_created", AuditEvent.kind, AuditEvent.created_at)
