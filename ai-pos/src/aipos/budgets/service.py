"""Reserve-then-commit budgets.

Every mutation locks the venture's budget account row with SELECT … FOR UPDATE
so two overlapping reads of "remaining" cannot both succeed.
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aipos.errors import BudgetExceeded, DomainError
from aipos.ledger.orm import AuditEvent, BudgetAccount, BudgetReservation, utcnow

ZERO = Decimal("0")


def _d(value: Decimal | int | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


def remaining_of(account: BudgetAccount) -> Decimal:
    return _d(account.cap_amount) - _d(account.committed_amount) - _d(account.reserved_amount)


async def audit(
    session: AsyncSession,
    kind: str,
    *,
    actor: str,
    payload: dict[str, Any],
    venture_id: UUID | None = None,
    work_item_id: UUID | None = None,
) -> None:
    session.add(
        AuditEvent(
            kind=kind,
            actor=actor,
            payload=payload,
            venture_id=venture_id,
            work_item_id=work_item_id,
        )
    )


async def lock_account(session: AsyncSession, venture_id: UUID, kind: str) -> BudgetAccount:
    stmt = (
        select(BudgetAccount)
        .where(BudgetAccount.venture_id == venture_id, BudgetAccount.kind == kind)
        .with_for_update()
    )
    account = (await session.execute(stmt)).scalar_one_or_none()
    if account is None:
        raise DomainError(
            "BUDGET_ACCOUNT_MISSING",
            f"no {kind} budget account for venture",
            status=409,
            details={"venture_id": str(venture_id), "kind": kind},
        )
    return account


async def reserve(
    session: AsyncSession,
    *,
    venture_id: UUID,
    kind: str,
    amount: Decimal,
    idempotency_key: str,
    work_item_id: UUID | None,
    actor: str,
) -> BudgetReservation:
    """Idempotent reserve. A repeated key does not increase `reserved_amount`."""
    amount = _d(amount)
    if amount < ZERO:
        raise DomainError("VALIDATION_ERROR", "reservation amount must be >= 0", status=422)

    existing = (
        await session.execute(
            select(BudgetReservation).where(BudgetReservation.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    account = await lock_account(session, venture_id, kind)
    if amount > ZERO:
        left = remaining_of(account)
        if amount > left:
            await audit(
                session,
                "deny",
                actor=actor,
                venture_id=venture_id,
                work_item_id=work_item_id,
                payload={
                    "reason": "budget",
                    "kind": kind,
                    "requested": str(amount),
                    "remaining": str(left),
                },
            )
            raise BudgetExceeded(
                "reservation would exceed the remaining budget",
                details={"kind": kind, "requested": str(amount), "remaining": str(left)},
            )
        account.reserved_amount = _d(account.reserved_amount) + amount

    row = BudgetReservation(
        venture_id=venture_id,
        work_item_id=work_item_id,
        kind=kind,
        amount=amount,
        consumed_amount=ZERO,
        status="reserved",
        idempotency_key=idempotency_key,
        created_at=utcnow(),
    )
    session.add(row)
    await session.flush()
    await audit(
        session,
        "reserve",
        actor=actor,
        venture_id=venture_id,
        work_item_id=work_item_id,
        payload={"kind": kind, "amount": str(amount), "idempotency_key": idempotency_key},
    )
    return row


async def commit_reservation(
    session: AsyncSession,
    *,
    idempotency_key: str,
    actor: str,
    actual: Decimal | None = None,
) -> BudgetReservation:
    row = (
        await session.execute(
            select(BudgetReservation)
            .where(BudgetReservation.idempotency_key == idempotency_key)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainError("RESERVATION_MISSING", "no reservation for that key", status=409)
    if row.status == "committed":
        return row
    if row.status != "reserved":
        raise DomainError("RESERVATION_NOT_OPEN", f"reservation is {row.status}", status=409)

    actual_amount = _d(row.amount if actual is None else actual)
    if actual_amount < ZERO or actual_amount > _d(row.amount):
        raise BudgetExceeded(
            "actual spend is outside the reservation",
            details={"actual": str(actual_amount), "reserved": str(row.amount)},
        )
    account = await lock_account(session, row.venture_id, row.kind)
    account.reserved_amount = _d(account.reserved_amount) - _d(row.amount)
    account.committed_amount = _d(account.committed_amount) + actual_amount
    if account.reserved_amount < ZERO:
        raise DomainError("BUDGET_INVARIANT", "reserved balance went negative", status=500)
    row.consumed_amount = actual_amount
    row.status = "committed"
    await audit(
        session,
        "commit",
        actor=actor,
        venture_id=row.venture_id,
        work_item_id=row.work_item_id,
        payload={
            "kind": row.kind,
            "actual": str(actual_amount),
            "idempotency_key": idempotency_key,
        },
    )
    return row


async def release_if_open(
    session: AsyncSession, *, idempotency_key: str, actor: str
) -> BudgetReservation | None:
    row = (
        await session.execute(
            select(BudgetReservation).where(BudgetReservation.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if row is None or row.status != "reserved":
        return None
    return await release_reservation(session, idempotency_key=idempotency_key, actor=actor)


async def release_reservation(
    session: AsyncSession, *, idempotency_key: str, actor: str
) -> BudgetReservation:
    row = (
        await session.execute(
            select(BudgetReservation)
            .where(BudgetReservation.idempotency_key == idempotency_key)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainError("RESERVATION_MISSING", "no reservation for that key", status=409)
    if row.status in {"released", "committed"}:
        return row
    account = await lock_account(session, row.venture_id, row.kind)
    account.reserved_amount = _d(account.reserved_amount) - _d(row.amount)
    if account.reserved_amount < ZERO:
        raise DomainError("BUDGET_INVARIANT", "reserved balance went negative", status=500)
    row.status = "released"
    await audit(
        session,
        "release",
        actor=actor,
        venture_id=row.venture_id,
        work_item_id=row.work_item_id,
        payload={"kind": row.kind, "amount": str(row.amount), "idempotency_key": idempotency_key},
    )
    return row


async def consume_from_reservation(
    session: AsyncSession,
    *,
    idempotency_key: str,
    actual: Decimal,
    actor: str,
) -> BudgetReservation:
    """Draw token/USD actuals from a still-open reservation without freeing unused headroom.

    The account-level hold stays until `commit_reservation` (the completion ack).
    A call that would exceed the reservation is rejected before any side effect.
    """
    actual = _d(actual)
    row = (
        await session.execute(
            select(BudgetReservation)
            .where(BudgetReservation.idempotency_key == idempotency_key)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.status != "reserved":
        raise BudgetExceeded(
            "no open reservation to consume",
            details={"idempotency_key": idempotency_key},
        )
    used = _d(row.consumed_amount) + actual
    if used > _d(row.amount):
        await audit(
            session,
            "deny",
            actor=actor,
            venture_id=row.venture_id,
            work_item_id=row.work_item_id,
            payload={
                "reason": "reservation_exhausted",
                "requested": str(actual),
                "consumed": str(row.consumed_amount),
            },
        )
        raise BudgetExceeded(
            "model call would exceed the reserved work-item budget",
            details={
                "requested": str(actual),
                "consumed": str(row.consumed_amount),
                "reserved": str(row.amount),
            },
        )
    row.consumed_amount = used
    return row
