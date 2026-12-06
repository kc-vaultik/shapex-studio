"""Write JSON Schema for the console. Run: python -m contracts.export_schema"""

import json
from pathlib import Path

from pydantic import BaseModel

from contracts.approvals import ApprovalCard, ApprovalDecisionIn
from contracts.budget import FeasibleSet, Proposal
from contracts.claims import ClaimIn, LedgerEntryIn
from contracts.handoff import HandoffEnvelope
from contracts.kill import KillCriterionIn
from contracts.receipt import CompletionReceipt
from contracts.work import VentureCreate, WorkItemCreate

MODELS: tuple[type[BaseModel], ...] = (
    HandoffEnvelope,
    CompletionReceipt,
    KillCriterionIn,
    ClaimIn,
    LedgerEntryIn,
    FeasibleSet,
    Proposal,
    VentureCreate,
    WorkItemCreate,
    ApprovalCard,
    ApprovalDecisionIn,
)


def main() -> None:
    out = Path(__file__).resolve().parent / "schemas"
    out.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        schema = model.model_json_schema()
        (out / f"{model.__name__}.json").write_text(
            json.dumps(schema, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
