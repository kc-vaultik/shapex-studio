"""Sender-side handoff contracts fail closed."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from contracts.handoff import HandoffBudget, HandoffEnvelope, HandoffInput, OutputSchema


def _valid() -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "schema_name": "HandoffEnvelope",
        "schema_version": 1,
        "task_id": uuid4(),
        "venture_id": uuid4(),
        "run_id": uuid4(),
        "trace_id": "abc",
        "from_agent": "control_plane",
        "to_agent": "builder",
        "objective": "Draft the offer",
        "boundaries": ["no external send"],
        "acceptance_criteria": ["lists assumptions"],
        "output_schema": OutputSchema(name="BuilderReport", version=1),
        "inputs": [
            HandoffInput(
                source="operator:work_item",
                fetched_at=now,
                method="operator_submission",
                confidence=Decimal("1"),
            )
        ],
        "context": {"objective": "Draft the offer"},
        "budget": HandoffBudget(tokens=100, usd=Decimal("1"), hours=Decimal("0")),
        "deadline": now,
        "terminal_states": ["done", "failed"],
        "idempotency_key": "k1",
        "payload": {"proposed_action": "none"},
    }


def test_valid_envelope_constructs() -> None:
    envelope = HandoffEnvelope.model_validate(_valid())
    assert envelope.context["objective"] == "Draft the offer"


def test_null_inputs_are_rejected() -> None:
    payload = _valid()
    payload["inputs"] = None
    with pytest.raises(ValidationError):
        HandoffEnvelope.model_validate(payload)


def test_omitted_context_is_rejected() -> None:
    payload = _valid()
    del payload["context"]
    with pytest.raises(ValidationError):
        HandoffEnvelope.model_validate(payload)


def test_null_context_is_rejected() -> None:
    payload = _valid()
    payload["context"] = None
    with pytest.raises(ValidationError):
        HandoffEnvelope.model_validate(payload)


def test_empty_context_is_rejected() -> None:
    payload = _valid()
    payload["context"] = {}
    with pytest.raises(ValidationError):
        HandoffEnvelope.model_validate(payload)


def test_missing_provenance_on_input_is_rejected() -> None:
    payload = _valid()
    payload["inputs"] = [{"source": "x"}]
    with pytest.raises(ValidationError):
        HandoffEnvelope.model_validate(payload)
