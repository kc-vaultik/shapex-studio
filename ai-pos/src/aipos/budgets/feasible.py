"""Feasible cash, hours, and token USD. Computed in code. Models may only propose inside it."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.ledger.orm import BudgetAccount, FeasibleSetSnapshot, utcnow
from contracts.budget import ClippedProposal, FeasibleSet, Proposal
from contracts.enums import LIVE_TRADE_TOOLS

ZERO = Decimal("0")

STAGE_CAP_USD: dict[str, Decimal] = {
    "idea": Decimal("25"),
    "validate": Decimal("100"),
    "build": Decimal("400"),
    "scale": Decimal("1000"),
    "kill": ZERO,
    "spinout": ZERO,
    "archived": ZERO,
}

BUCKET_CAP_USD: dict[str, Decimal] = {
    "core": Decimal("500"),
    "cashflow": Decimal("200"),
    "option": Decimal("100"),
    "experiment": Decimal("50"),
}

# Actions the control plane may propose. Live trades are never added.
_STAGE_ACTIONS: dict[str, tuple[str, ...]] = {
    "idea": ("research_readonly", "draft_local", "register_kill_criteria", "propose_validate"),
    "validate": ("research_readonly", "draft_local", "propose_build", "propose_kill"),
    "build": ("research_readonly", "draft_local", "propose_scale", "propose_kill"),
    "scale": ("research_readonly", "draft_local", "propose_spinout", "propose_kill"),
    "kill": ("close_out",),
    "spinout": ("close_out",),
    "archived": (),
}

_NEEDS_HOURS = frozenset({"propose_validate", "propose_build", "propose_scale", "draft_local"})
_NEEDS_CASH = frozenset({"propose_scale", "propose_build"})


def _d(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _account_map(rows: list[BudgetAccount]) -> dict[str, BudgetAccount]:
    return {row.kind: row for row in rows}


def compute_feasible_set(
    *,
    venture_id: UUID,
    stage: str,
    bucket: str,
    accounts: list[BudgetAccount],
) -> FeasibleSet:
    by_kind = _account_map(accounts)

    def bal(kind: str) -> tuple[Decimal, Decimal, Decimal]:
        row = by_kind.get(kind)
        if row is None:
            return ZERO, ZERO, ZERO
        cap = _d(row.cap_amount)
        committed = _d(row.committed_amount)
        reserved = _d(row.reserved_amount)
        return cap - committed - reserved, reserved, committed

    rem_usd, res_usd, com_usd = bal("usd")
    rem_cash, res_cash, _com_cash = bal("cash_cents")
    rem_hours, res_hours, _com_hours = bal("operator_hours")
    rem_tokens, res_tokens, _com_tokens = bal("tokens")

    stage_cap = STAGE_CAP_USD.get(stage, ZERO)
    bucket_cap = BUCKET_CAP_USD.get(bucket, ZERO)
    # Stage and bucket caps limit additional committed USD. Reserved funds still count as used.
    usd_used = com_usd + res_usd
    stage_room = max(stage_cap - usd_used, ZERO)
    bucket_room = max(bucket_cap - usd_used, ZERO)
    effective = min(rem_usd, stage_room, bucket_room)

    actions = list(_STAGE_ACTIONS.get(stage, ()))
    if rem_hours <= ZERO:
        actions = [item for item in actions if item not in _NEEDS_HOURS]
    if effective <= ZERO and rem_cash <= ZERO:
        actions = [item for item in actions if item not in _NEEDS_CASH]
    actions = [item for item in actions if item not in LIVE_TRADE_TOOLS]

    # Token USD is a view: remaining tokens priced at the smallest model input rate.
    token_usd = rem_tokens * Decimal("0.000001")
    return FeasibleSet(
        venture_id=venture_id,
        stage=stage,
        bucket=bucket,
        remaining_usd=rem_usd,
        reserved_usd=res_usd,
        committed_usd=com_usd,
        remaining_cash_cents=int(rem_cash),
        reserved_cash_cents=int(res_cash),
        remaining_operator_hours=rem_hours,
        reserved_operator_hours=res_hours,
        remaining_tokens=int(rem_tokens),
        reserved_tokens=int(res_tokens),
        remaining_token_usd=token_usd,
        stage_cap_usd=stage_cap,
        bucket_cap_usd=bucket_cap,
        effective_remaining_usd=effective,
        allowed_actions=actions,
    )


def clip_proposal(proposal: Proposal, feasible: FeasibleSet) -> ClippedProposal:
    """Drop anything outside the feasible set. Never widen an action or an amount."""
    if proposal.venture_id != feasible.venture_id:
        return ClippedProposal(
            venture_id=proposal.venture_id,
            action=None,
            hours=ZERO,
            usd=ZERO,
            clipped=True,
            reason="venture_mismatch",
        )
    if proposal.action not in feasible.allowed_actions or proposal.action in LIVE_TRADE_TOOLS:
        return ClippedProposal(
            venture_id=proposal.venture_id,
            action=None,
            hours=ZERO,
            usd=ZERO,
            clipped=True,
            reason="not_in_allowed_actions",
        )
    hours = min(_d(proposal.hours), feasible.remaining_operator_hours)
    usd = min(_d(proposal.usd), feasible.effective_remaining_usd)
    clipped = hours != _d(proposal.hours) or usd != _d(proposal.usd)
    reason = "clipped_to_remaining" if clipped else None
    return ClippedProposal(
        venture_id=proposal.venture_id,
        action=proposal.action,
        hours=hours,
        usd=usd,
        clipped=clipped,
        reason=reason,
    )


def allocate_week(
    proposals: list[Proposal],
    sets: dict[UUID, FeasibleSet],
    *,
    operator_hours: Decimal,
) -> list[ClippedProposal]:
    """Greedy clip. Hours and USD never exceed the venture set or the operator week."""
    hours_left = _d(operator_hours)
    usd_left_by_bucket: dict[str, Decimal] = {}
    assigned: list[ClippedProposal] = []
    for proposal in proposals:
        feasible = sets.get(proposal.venture_id)
        if feasible is None:
            assigned.append(
                ClippedProposal(
                    venture_id=proposal.venture_id,
                    action=None,
                    hours=ZERO,
                    usd=ZERO,
                    clipped=True,
                    reason="unknown_venture",
                )
            )
            continue
        clipped = clip_proposal(proposal, feasible)
        if clipped.action is None:
            assigned.append(clipped)
            continue
        bucket_left = usd_left_by_bucket.get(feasible.bucket, feasible.bucket_cap_usd)
        hours = min(clipped.hours, hours_left)
        usd = min(clipped.usd, bucket_left, feasible.effective_remaining_usd)
        changed = hours != clipped.hours or usd != clipped.usd
        hours_left -= hours
        usd_left_by_bucket[feasible.bucket] = bucket_left - usd
        assigned.append(
            ClippedProposal(
                venture_id=proposal.venture_id,
                action=clipped.action,
                hours=hours,
                usd=usd,
                clipped=clipped.clipped or changed,
                reason="clipped_to_week" if changed else clipped.reason,
            )
        )
    return assigned


async def load_feasible_set(
    session: AsyncSession, venture_id: UUID, stage: str, bucket: str | None
) -> FeasibleSet:
    bucket = bucket or ""
    rows = list(
        (
            await session.execute(
                select(BudgetAccount).where(BudgetAccount.venture_id == venture_id)
            )
        ).scalars()
    )
    return compute_feasible_set(venture_id=venture_id, stage=stage, bucket=bucket, accounts=rows)


async def persist_snapshot(
    session: AsyncSession,
    feasible: FeasibleSet,
    *,
    work_item_id: UUID | None = None,
) -> None:
    body: dict[str, Any] = feasible.model_dump(mode="json")
    session.add(
        FeasibleSetSnapshot(
            venture_id=feasible.venture_id,
            work_item_id=work_item_id,
            body=body,
            created_at=utcnow(),
        )
    )
