"""HandoffEnvelope schema v1.

`context` is required even though ARCHITECTURE.md §8.1 lists `inputs` and
`payload` without that name. Days 1–30 acceptance rejects a missing or null
`context` (the silent-null failure mode). Both are enforced. See DECISIONS.md.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contracts.provenance import Provenance


class OutputSchema(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    name: str = Field(min_length=1)
    version: int = Field(ge=1)


class HandoffInput(Provenance):
    """One sourced input. `claim_id` stays optional; the other provenance fields do not."""


class HandoffBudget(BaseModel):
    """Reserved remaining feasible set handed to the receiver. Omitted fields are not zero-filled."""

    model_config = ConfigDict(strict=True, extra="forbid")

    tokens: int = Field(ge=0)
    usd: Decimal = Field(ge=Decimal("0"))
    hours: Decimal = Field(ge=Decimal("0"))


class HandoffEnvelope(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    schema_name: str = Field(min_length=1)
    schema_version: int = Field(ge=1)
    task_id: UUID
    venture_id: UUID
    run_id: UUID
    trace_id: str = Field(min_length=1)
    from_agent: str = Field(min_length=1)
    to_agent: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    boundaries: list[str] = Field(min_length=1)
    acceptance_criteria: list[str] = Field(min_length=1)
    output_schema: OutputSchema
    inputs: list[HandoffInput] = Field(min_length=1)
    # Non-empty object. `{}` and null are both rejected so coercion cannot hide a dropped context.
    context: dict[str, Any] = Field(min_length=1)
    budget: HandoffBudget
    deadline: datetime
    terminal_states: list[str] = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)
    payload: dict[str, Any]

    @field_validator("context")
    @classmethod
    def context_must_be_present_object(cls, value: dict[str, Any]) -> dict[str, Any]:
        if not value:
            raise ValueError("context must be a non-empty object")
        return value

    @field_validator("deadline")
    @classmethod
    def deadline_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("deadline must be timezone-aware")
        return value

    @field_validator("boundaries", "acceptance_criteria", "terminal_states")
    @classmethod
    def no_blank_items(cls, value: list[str]) -> list[str]:
        if any(item.strip() == "" for item in value):
            raise ValueError("list items must be non-empty strings")
        return value
