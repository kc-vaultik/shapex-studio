"""Claims and ledger rows. Agents may cite ids, never free-recalled numbers."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from contracts.provenance import Provenance


class ClaimIn(Provenance):
    statement: str = Field(min_length=1)
    stakes: str = "normal"
    human_attestation: bool = False
    independent_source_count: int = Field(default=1, ge=1)

    @field_validator("statement", "stakes")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("field must be non-empty")
        return value

    @field_validator("stakes")
    @classmethod
    def known_stakes(cls, value: str) -> str:
        if value not in {"normal", "high"}:
            raise ValueError("stakes must be normal or high")
        return value

    def require_corroboration(self) -> None:
        """High-stakes facts need two sources or a human attestation."""
        if (
            self.stakes == "high"
            and self.independent_source_count < 2
            and not self.human_attestation
        ):
            raise ValueError(
                "high-stakes claims need two independent sources or a human attestation"
            )


class LedgerEntryIn(Provenance):
    metric: str = Field(min_length=1)
    value: Decimal
    unit: str = Field(min_length=1)

    @field_validator("metric", "unit")
    @classmethod
    def non_blank(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("field must be non-empty")
        return value


class ClaimDraft(BaseModel):
    """What a read-only research node is allowed to return."""

    model_config = ConfigDict(strict=True, extra="forbid")

    statement: str = Field(min_length=1)
    provenance: Provenance


class ClaimBatch(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    claims: list[ClaimDraft]


class LedgerEntryView(LedgerEntryIn):
    id: UUID
    venture_id: UUID
    created_at: datetime
