"""Provenance required on every ledger fact and handoff input.

Mapped onto W3C PROV: the claim is an Entity, `method` is an Activity,
the operator or agent is associated separately, and `source` is what was used.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _reject_blank(value: str, field: str) -> str:
    if value.strip() == "":
        raise ValueError(f"{field} must be a non-empty string")
    return value


class Provenance(BaseModel):
    """Mandatory fields. Missing or null values raise; they are not coerced to empty."""

    model_config = ConfigDict(strict=True, extra="forbid")

    source: str = Field(min_length=1)
    fetched_at: datetime
    method: str = Field(min_length=1)
    confidence: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    claim_id: UUID | None = None

    @field_validator("source", "method")
    @classmethod
    def strip_required(cls, value: str, info: object) -> str:
        field = getattr(info, "field_name", "field")
        return _reject_blank(value, str(field))

    @field_validator("fetched_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("fetched_at must be timezone-aware")
        return value

    @field_validator("confidence")
    @classmethod
    def confidence_not_bool(cls, value: Decimal) -> Decimal:
        # strict mode already rejects bool for Decimal; keep the range check local.
        return value
