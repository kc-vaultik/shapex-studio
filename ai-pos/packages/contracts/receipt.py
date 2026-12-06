"""Completion is an acknowledged write, not the absence of an error."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CostActuals(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    usd: Decimal = Field(ge=Decimal("0"))
    operator_hours: Decimal = Field(ge=Decimal("0"))
    cash_cents: int = Field(ge=0)


class CompletionReceipt(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    work_item_id: UUID
    idempotency_key: str = Field(min_length=1)
    artifact_ids: list[UUID]
    claim_ids: list[UUID]
    cost_actuals: CostActuals
    verifier_pass: bool
    schema_version: int = Field(ge=1)
    created_at: datetime
    acknowledged_at: datetime | None = None

    @field_validator("created_at", "acknowledged_at")
    @classmethod
    def aware(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("timestamps must be timezone-aware")
        return value

    @property
    def is_acknowledged(self) -> bool:
        return self.acknowledged_at is not None
