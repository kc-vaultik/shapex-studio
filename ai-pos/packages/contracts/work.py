"""Work items and venture write models used by the API."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from contracts.budget import BudgetCaps
from contracts.enums import VentureStage, VentureStatus, VentureType, WorkItemStatus


class VentureCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    venture_type: VentureType
    bucket: str = Field(min_length=1)
    thesis: str = Field(min_length=1)
    budgets: BudgetCaps


class StageTransitionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_stage: VentureStage
    reason: str = Field(min_length=1)
    operator_confirmed: bool


class WorkItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(min_length=1)
    estimated_usd: Decimal = Field(ge=Decimal("0"))
    estimated_tokens: int = Field(ge=0)
    estimated_hours: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    needs_research: bool = False
    proposed_action: str = "none"
    action_args: dict[str, Any] = Field(default_factory=dict)
    public_acceptance_criteria: list[str] = Field(min_length=1)
    idempotency_key: str | None = None
    # Dev/test seam. Ignored when AIPOS_ENV is prod.
    force_invalid_handoff: bool = False
    hidden_rubric: str | None = None
    verifier_should_fail_times: int = Field(default=0, ge=0)
    max_rev: int = Field(default=2, ge=0)
    deadline: datetime | None = None


class WorkItemView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    venture_id: UUID
    status: WorkItemStatus
    objective: str
    thread_id: str
    parent_thread_id: str
    idempotency_key: str
    receipt_acknowledged: bool
    proposed_action: str


class VentureView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    venture_type: VentureType
    bucket: str
    stage: VentureStage
    status: VentureStatus
    thesis: str
