"""Strict Pydantic contracts for AI-POS. No I/O."""

from contracts.approvals import ApprovalCard, ApprovalDecisionIn
from contracts.budget import (
    BudgetCaps,
    BudgetRemaining,
    Estimate,
    FeasibleSet,
    Proposal,
)
from contracts.claims import ClaimBatch, ClaimIn, LedgerEntryIn
from contracts.enums import (
    STRATEGIC_BUCKETS,
    ApprovalStatus,
    BudgetReservationStatus,
    EnvironmentName,
    KillCriterionStatus,
    OwnerRole,
    Recommendation,
    ReservationKind,
    VentureStage,
    VentureStatus,
    VentureType,
    WorkItemStatus,
)
from contracts.errors import ErrorBody
from contracts.handoff import HandoffEnvelope, HandoffInput, OutputSchema
from contracts.kill import KillCriterionIn, Measurement
from contracts.provenance import Provenance
from contracts.receipt import CompletionReceipt, CostActuals
from contracts.work import WorkItemCreate, WorkItemView

__all__ = [
    "STRATEGIC_BUCKETS",
    "ApprovalCard",
    "ApprovalDecisionIn",
    "ApprovalStatus",
    "BudgetCaps",
    "BudgetRemaining",
    "BudgetReservationStatus",
    "ClaimBatch",
    "ClaimIn",
    "CompletionReceipt",
    "CostActuals",
    "EnvironmentName",
    "ErrorBody",
    "Estimate",
    "FeasibleSet",
    "HandoffEnvelope",
    "HandoffInput",
    "KillCriterionIn",
    "KillCriterionStatus",
    "LedgerEntryIn",
    "Measurement",
    "OutputSchema",
    "OwnerRole",
    "Proposal",
    "Provenance",
    "Recommendation",
    "ReservationKind",
    "VentureStage",
    "VentureStatus",
    "VentureType",
    "WorkItemStatus",
    "WorkItemCreate",
    "WorkItemView",
]
