"""Feasible-set clipping is code, not a model."""

from decimal import Decimal
from uuid import uuid4

from aipos.budgets.feasible import STAGE_CAP_USD, clip_proposal, compute_feasible_set
from aipos.ledger.orm import BudgetAccount
from contracts.budget import Proposal


def _account(kind: str, cap: str, committed: str = "0", reserved: str = "0") -> BudgetAccount:
    return BudgetAccount(
        venture_id=uuid4(),
        kind=kind,
        cap_amount=Decimal(cap),
        committed_amount=Decimal(committed),
        reserved_amount=Decimal(reserved),
    )


def test_clip_drops_actions_outside_the_set() -> None:
    venture_id = uuid4()
    feasible = compute_feasible_set(
        venture_id=venture_id,
        stage="idea",
        bucket="experiment",
        accounts=[
            _account("usd", "100"),
            _account("cash_cents", "0"),
            _account("operator_hours", "4"),
            _account("tokens", "1000"),
        ],
    )
    assert "live_trade" not in feasible.allowed_actions
    assert "place_order" not in feasible.allowed_actions
    assert feasible.effective_remaining_usd == min(Decimal("100"), STAGE_CAP_USD["idea"])
    clipped = clip_proposal(
        Proposal(venture_id=venture_id, action="live_trade", hours=Decimal("1"), usd=Decimal("10")),
        feasible,
    )
    assert clipped.action is None
    assert clipped.reason == "not_in_allowed_actions"
    kept = clip_proposal(
        Proposal(
            venture_id=venture_id,
            action="research_readonly",
            hours=Decimal("10"),
            usd=Decimal("1000"),
        ),
        feasible,
    )
    assert kept.action == "research_readonly"
    assert kept.hours == Decimal("4")
    assert kept.usd == feasible.effective_remaining_usd
    assert kept.clipped is True


def test_zero_hours_removes_hour_consuming_actions() -> None:
    venture_id = uuid4()
    feasible = compute_feasible_set(
        venture_id=venture_id,
        stage="idea",
        bucket="experiment",
        accounts=[
            _account("usd", "10"),
            _account("operator_hours", "0"),
            _account("tokens", "10"),
            _account("cash_cents", "0"),
        ],
    )
    assert "draft_local" not in feasible.allowed_actions
    assert "research_readonly" in feasible.allowed_actions
