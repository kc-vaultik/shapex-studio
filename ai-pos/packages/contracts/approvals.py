"""Approval cards carried by LangGraph interrupt()."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApprovalCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    work_item_id: UUID
    venture_id: UUID
    action_class: str = Field(min_length=1)
    args: dict[str, Any]
    idempotency_key: str = Field(min_length=1)


class ApprovalDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "edit", "reject"]
    args: dict[str, Any] | None = None
    reason: str | None = None
