"""Sender-side handoff validation. Invalid envelopes raise; they are not coerced."""

import json
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from contracts.handoff import HandoffBudget, HandoffEnvelope, HandoffInput, OutputSchema


def jsonable(payload: object) -> Any:
    return json.loads(json.dumps(payload, default=str))


def build_envelope(state: dict[str, Any], *, now: datetime) -> HandoffEnvelope:
    deadline_raw = state["deadline"]
    deadline = (
        datetime.fromisoformat(deadline_raw) if isinstance(deadline_raw, str) else deadline_raw
    )
    criteria = list(state["public_acceptance_criteria"])
    return HandoffEnvelope(
        schema_name="HandoffEnvelope",
        schema_version=1,
        task_id=UUID(str(state["work_item_id"])),
        venture_id=UUID(str(state["venture_id"])),
        run_id=UUID(str(state["run_id"])),
        trace_id=str(state["trace_id"]),
        from_agent="control_plane",
        to_agent="builder",
        objective=str(state["objective"]),
        boundaries=["single write thread", "no external side effects", "cite ledger ids only"],
        acceptance_criteria=criteria,
        output_schema=OutputSchema(name="BuilderReport", version=1),
        inputs=[
            HandoffInput(
                source="operator:work_item",
                fetched_at=now,
                method="operator_submission",
                confidence=Decimal("1"),
                claim_id=None,
            )
        ],
        context={
            "objective": str(state["objective"]),
            "acceptance_criteria": criteria,
        },
        budget=HandoffBudget(
            tokens=int(state.get("estimated_tokens") or 0),
            usd=Decimal(str(state["estimated_usd"])),
            hours=Decimal(str(state.get("estimated_hours") or "0")),
        ),
        deadline=deadline,
        terminal_states=["done", "failed", "rolled_back"],
        idempotency_key=str(state["idempotency_key"]),
        payload={"proposed_action": state.get("proposed_action", "none")},
    )


def validate_outgoing(
    state: dict[str, Any], *, now: datetime
) -> tuple[HandoffEnvelope | None, dict[str, Any], ValidationError | None]:
    """Return the envelope, a JSON payload, and the error if the sender must stop.

    The happy path trusts the strict constructor. The invalid-handoff seam nulls
    `context` and validates that dict again so a null cannot be coerced through.
    """
    envelope = build_envelope(state, now=now)
    if not state.get("force_invalid_handoff"):
        return envelope, jsonable(envelope.model_dump(mode="python")), None
    raw = envelope.model_dump(mode="python")
    raw["context"] = None
    try:
        HandoffEnvelope.model_validate(raw)
    except ValidationError as exc:
        sent = jsonable(raw)
        sent["context"] = None
        return None, sent, exc
    raise RuntimeError("force_invalid_handoff did not fail validation")
