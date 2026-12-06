"""Pre-registered kill criteria. All four parts are required, and the builder cannot own them."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contracts.enums import KillCriterionStatus, OwnerRole


class Measurement(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    method: str = Field(min_length=1)
    ledger_selector: str = Field(min_length=1)

    @field_validator("method", "ledger_selector")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("measurement fields must be non-empty")
        return value


class KillCriterionIn(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    threshold: str = Field(min_length=1)
    measurement: Measurement
    deadline: datetime
    owner_role: OwnerRole
    status: KillCriterionStatus = KillCriterionStatus.active

    @field_validator("threshold")
    @classmethod
    def threshold_present(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("threshold is required")
        return value

    @field_validator("deadline")
    @classmethod
    def deadline_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("deadline must be timezone-aware")
        return value

    @field_validator("owner_role")
    @classmethod
    def not_builder(cls, value: OwnerRole) -> OwnerRole:
        if value.value == "builder":
            raise ValueError("owner_role must not be builder")
        return value


class KillCriterionView(KillCriterionIn):
    model_config = ConfigDict(strict=True, extra="forbid")

    id: UUID
    venture_id: UUID
    registered_at: datetime
