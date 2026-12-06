"""Budgets, reservations, and the code-computed feasible set."""

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from contracts.enums import BudgetReservationStatus, ReservationKind


class BudgetCaps(BaseModel):
    """Operator-set caps. Every kind is required so a missing cap cannot become zero."""

    model_config = ConfigDict(extra="forbid")

    usd: Decimal = Field(ge=Decimal("0"))
    cash_cents: int = Field(ge=0)
    operator_hours: Decimal = Field(ge=Decimal("0"))
    tokens: int = Field(ge=0)


class Estimate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReservationKind
    amount: Decimal = Field(ge=Decimal("0"))


class BudgetRemaining(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usd: Decimal
    cash_cents: int
    operator_hours: Decimal
    tokens: int
    reserved_usd: Decimal
    reserved_cash_cents: int
    reserved_operator_hours: Decimal
    reserved_tokens: int


class FeasibleSet(BaseModel):
    """Computed in Python. An LLM may propose only inside `allowed_actions`."""

    model_config = ConfigDict(extra="forbid")

    venture_id: UUID
    stage: str
    bucket: str
    remaining_usd: Decimal
    reserved_usd: Decimal
    committed_usd: Decimal
    remaining_cash_cents: int
    reserved_cash_cents: int
    remaining_operator_hours: Decimal
    reserved_operator_hours: Decimal
    remaining_tokens: int
    reserved_tokens: int
    remaining_token_usd: Decimal
    stage_cap_usd: Decimal
    bucket_cap_usd: Decimal
    effective_remaining_usd: Decimal
    allowed_actions: list[str]


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venture_id: UUID
    action: str = Field(min_length=1)
    hours: Decimal = Field(ge=Decimal("0"))
    usd: Decimal = Field(ge=Decimal("0"))


class ClippedProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    venture_id: UUID
    action: str | None
    hours: Decimal
    usd: Decimal
    clipped: bool
    reason: str | None = None


class ReservationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    venture_id: UUID
    work_item_id: UUID | None
    kind: ReservationKind
    amount: Decimal
    status: BudgetReservationStatus
    idempotency_key: str
