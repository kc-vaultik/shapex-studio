"""Side effects that run only after the policy gateway has allowed the tool call.

They share the gateway's transaction. A denied call never reaches this module.
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from aipos.budgets.service import lock_account
from aipos.errors import DomainError
from aipos.ledger.orm import SharedMemoryItem, StageHistory, Venture, utcnow
from contracts.enums import LEGAL_STAGE_TRANSITIONS, TERMINAL_STAGES


async def apply_tool(
    session: AsyncSession, *, venture_id: UUID, tool_name: str, args: dict[str, Any]
) -> dict[str, Any] | None:
    """Return a result for tools that mutate the ledger. None lets the caller use the echo tool."""
    if tool_name == "raise_budget":
        return await _raise_budget(session, venture_id, args)
    if tool_name == "scale_venture":
        return await _transition(
            session, venture_id, "scale", str(args.get("reason") or "operator scale")
        )
    if tool_name == "kill_venture":
        return await _transition(
            session, venture_id, "kill", str(args.get("reason") or "operator kill")
        )
    if tool_name == "set_unit_status":
        return await _set_status(session, venture_id, str(args.get("status") or ""))
    if tool_name == "set_priority":
        return await _set_priority(session, venture_id, args.get("priority"))
    if tool_name == "set_goal":
        return await _set_goal(session, venture_id, str(args.get("thesis") or ""))
    if tool_name == "record_directive":
        return await _directive(session, venture_id, str(args.get("body") or ""))
    return None


async def _venture(session: AsyncSession, venture_id: UUID) -> Venture:
    venture = await session.get(Venture, venture_id)
    if venture is None:
        raise DomainError("VENTURE_MISSING", "venture not found", status=404)
    return venture


async def _raise_budget(
    session: AsyncSession, venture_id: UUID, args: dict[str, Any]
) -> dict[str, Any]:
    kind = str(args.get("kind") or "")
    if kind not in {"usd", "cash_cents", "operator_hours", "tokens"}:
        raise DomainError("VALIDATION_ERROR", "budget kind is not recognized", status=422)
    if "new_cap" not in args:
        raise DomainError("VALIDATION_ERROR", "new_cap is required", status=422)
    new_cap = Decimal(str(args["new_cap"]))
    if new_cap < 0:
        raise DomainError("VALIDATION_ERROR", "new_cap must be >= 0", status=422)
    account = await lock_account(session, venture_id, kind)
    outstanding = Decimal(account.committed_amount) + Decimal(account.reserved_amount)
    if new_cap < outstanding:
        raise DomainError(
            "BUDGET_EXCEEDED",
            "new cap is below committed plus reserved funds",
            status=409,
            details={"outstanding": str(outstanding), "new_cap": str(new_cap)},
        )
    account.cap_amount = new_cap
    return {"ok": True, "kind": kind, "new_cap": str(new_cap)}


async def _transition(
    session: AsyncSession, venture_id: UUID, to_stage: str, reason: str
) -> dict[str, Any]:
    venture = await _venture(session, venture_id)
    allowed = LEGAL_STAGE_TRANSITIONS[venture.stage]
    if to_stage not in allowed:
        raise DomainError(
            "ILLEGAL_STAGE_TRANSITION",
            f"cannot move {venture.stage} to {to_stage}",
            status=422,
            details={"from": venture.stage, "to": to_stage},
        )
    previous = venture.stage
    venture.stage = to_stage
    if to_stage in TERMINAL_STAGES:
        venture.status = "terminal"
    venture.updated_at = utcnow()
    session.add(
        StageHistory(
            venture_id=venture.id,
            from_stage=previous,
            to_stage=to_stage,
            reason=reason,
            actor="operator",
        )
    )
    return {"ok": True, "from": previous, "to": to_stage}


async def _set_status(session: AsyncSession, venture_id: UUID, status: str) -> dict[str, Any]:
    if status not in {"hold", "active"}:
        raise DomainError("VALIDATION_ERROR", "status must be hold or active", status=422)
    venture = await _venture(session, venture_id)
    if venture.stage in TERMINAL_STAGES and status == "active":
        raise DomainError("TERMINAL_VENTURE", "a terminal venture cannot be resumed", status=409)
    venture.status = status
    venture.updated_at = utcnow()
    return {"ok": True, "status": status}


async def _set_priority(session: AsyncSession, venture_id: UUID, raw: object) -> dict[str, Any]:
    try:
        priority = int(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise DomainError("VALIDATION_ERROR", "priority must be an integer", status=422) from exc
    if priority < 0 or priority > 100:
        raise DomainError("VALIDATION_ERROR", "priority must be between 0 and 100", status=422)
    venture = await _venture(session, venture_id)
    venture.priority = priority
    venture.updated_at = utcnow()
    return {"ok": True, "priority": priority}


async def _set_goal(session: AsyncSession, venture_id: UUID, thesis: str) -> dict[str, Any]:
    cleaned = thesis.strip()
    if not cleaned:
        raise DomainError("VALIDATION_ERROR", "goal text is required", status=422)
    venture = await _venture(session, venture_id)
    venture.thesis = cleaned
    venture.updated_at = utcnow()
    return {"ok": True, "thesis": cleaned}


async def _directive(session: AsyncSession, venture_id: UUID, body: str) -> dict[str, Any]:
    cleaned = body.strip()
    if not cleaned:
        raise DomainError("VALIDATION_ERROR", "directive text is required", status=422)
    await _venture(session, venture_id)
    session.add(
        SharedMemoryItem(
            venture_id=venture_id,
            kind="directive",
            body={"text": cleaned, "actor": "operator"},
        )
    )
    return {"ok": True, "text": cleaned}
