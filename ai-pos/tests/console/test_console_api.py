"""Console endpoints. Operator writes go through the gateway or a HITL work item."""

from decimal import Decimal
from uuid import UUID

from httpx import AsyncClient
from sqlalchemy import text

from aipos.runtime import AppRuntime


async def _venture(client: AsyncClient, *, usd: str = "30", stage_ready: bool = False) -> str:
    created = await client.post(
        "/ventures",
        json={
            "name": "Console unit",
            "venture_type": "saas",
            "bucket": "core",
            "thesis": "Ship the board before adding another agent.",
            "budgets": {"usd": usd, "cash_cents": 0, "operator_hours": "6", "tokens": 5000},
        },
    )
    assert created.status_code == 201, created.text
    venture_id = created.json()["id"]
    if stage_ready:
        for target in ("validate", "build"):
            moved = await client.post(
                f"/ventures/{venture_id}/stage-transitions",
                json={"to_stage": target, "reason": "gate passed", "operator_confirmed": True},
            )
            assert moved.status_code == 200, moved.text
    return venture_id


async def test_portfolio_overview_reports_freshness_and_kill_date(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    criterion = await client.post(
        f"/ventures/{venture_id}/kill-criteria",
        json={
            "threshold": "5 paying teams",
            "measurement": {"method": "count", "ledger_selector": "metrics.paying_teams"},
            "deadline": "2026-12-20T00:00:00+00:00",
            "owner_role": "verifier",
        },
    )
    assert criterion.status_code == 201, criterion.text
    ledger = await client.post(
        f"/ventures/{venture_id}/ledger-entries",
        json={
            "metric": "paying_teams",
            "value": "1",
            "unit": "count",
            "source": "billing export",
            "fetched_at": "2026-01-01T00:00:00+00:00",
            "method": "sql_count",
            "confidence": "0.9",
        },
    )
    assert ledger.status_code == 201, ledger.text
    overview = await client.get("/console/portfolio")
    assert overview.status_code == 200, overview.text
    card = next(item for item in overview.json()["ventures"] if item["id"] == venture_id)
    assert card["stage"] == "idea"
    assert card["budgets"]["usd"]["cap"] == "30.000000"
    assert card["metrics"][0]["freshness"] == "stale"
    assert card["metrics"][0]["source"] == "billing export"
    assert card["next_kill"]["threshold"] == "5 paying teams"
    assert any(alert["code"] == "stale_metric" for alert in card["alerts"])
    assert card["health"] in {"watch", "critical"}


async def test_directive_pause_and_goal_are_audited_gateway_calls(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    venture_id = await _venture(client)
    note = await client.post(
        f"/ventures/{venture_id}/directives",
        json={"body": "Call the two bookkeepers before Friday."},
    )
    assert note.status_code == 201, note.text
    paused = await client.post(f"/ventures/{venture_id}/status", json={"status": "hold"})
    assert paused.status_code == 200, paused.text
    goal = await client.post(
        f"/ventures/{venture_id}/goal",
        json={"thesis": "Validate the diagnostic before hiring."},
    )
    assert goal.status_code == 200, goal.text
    priority = await client.post(f"/ventures/{venture_id}/priority", json={"priority": 70})
    assert priority.status_code == 200, priority.text
    unit = await client.get(f"/console/ventures/{venture_id}")
    assert unit.status_code == 200, unit.text
    body = unit.json()
    assert body["status"] == "hold"
    assert body["priority"] == 70
    assert body["thesis"] == "Validate the diagnostic before hiring."
    assert body["directives"][0]["text"] == "Call the two bookkeepers before Friday."
    async with runtime.session_factory() as session:
        tools = (
            (
                await session.execute(
                    text(
                        "SELECT payload->>'tool' FROM audit_events WHERE venture_id = :id AND kind = 'allow' "
                        "ORDER BY created_at"
                    ),
                    {"id": venture_id},
                )
            )
            .scalars()
            .all()
        )
    assert {"record_directive", "set_unit_status", "set_goal", "set_priority"} <= set(tools)
    resumed = await client.post(f"/ventures/{venture_id}/status", json={"status": "active"})
    assert resumed.status_code == 200, resumed.text


async def test_budget_change_waits_for_approval_then_applies(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    venture_id = await _venture(client, usd="40", stage_ready=True)
    before = await _cap(runtime, venture_id)
    proposed = await client.post(
        f"/ventures/{venture_id}/budget-adjustments",
        json={"kind": "usd", "new_cap": "55", "reason": "fund the build gate"},
    )
    assert proposed.status_code == 202, proposed.text
    assert proposed.json()["status"] == "awaiting_approval"
    assert await _cap(runtime, venture_id) == before
    approvals = await client.get("/console/approvals")
    pending = [
        row
        for row in approvals.json()
        if row["venture_id"] == venture_id
        and row["status"] == "pending"
        and row["action_class"] == "raise_budget"
    ]
    assert len(pending) == 1
    assert pending[0]["venture_name"] == "Console unit"
    assert pending[0]["objective"]
    decided = await client.post(
        f"/approvals/{pending[0]['id']}/decision",
        json={"decision": "approve", "reason": "operator console"},
    )
    assert decided.status_code == 200, decided.text
    assert await _cap(runtime, venture_id) == Decimal("55.000000")


async def test_kill_proposal_does_not_change_stage_until_approved(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    proposed = await client.post(
        f"/ventures/{venture_id}/proposals",
        json={"action": "kill_venture", "reason": "the interviews did not repeat"},
    )
    assert proposed.status_code == 202, proposed.text
    assert proposed.json()["status"] == "awaiting_approval"
    current = await client.get(f"/ventures/{venture_id}")
    assert current.json()["stage"] == "idea"
    illegal = await client.post(
        f"/ventures/{venture_id}/proposals",
        json={"action": "scale_venture", "reason": "skip ahead"},
    )
    assert illegal.status_code == 422
    assert illegal.json()["code"] == "ILLEGAL_STAGE_TRANSITION"
    approvals = await client.get("/console/approvals")
    pending = [
        row
        for row in approvals.json()
        if row["venture_id"] == venture_id and row["status"] == "pending"
    ]
    rejected = await client.post(
        f"/approvals/{pending[0]['id']}/decision",
        json={"decision": "reject", "reason": "keep the notes"},
    )
    assert rejected.status_code == 200, rejected.text
    after = await client.get(f"/ventures/{venture_id}")
    assert after.json()["stage"] == "idea"


async def test_ops_lists_workflows_and_audit(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    await client.post(f"/ventures/{venture_id}/status", json={"status": "hold"})
    ops = await client.get("/console/ops")
    assert ops.status_code == 200, ops.text
    body = ops.json()
    assert any(row["kind"] == "allow" and row["venture_id"] == venture_id for row in body["audit"])
    assert "workflows" in body and "cost_by_model" in body and "denials" in body


async def _cap(runtime: AppRuntime, venture_id: str) -> Decimal:
    async with runtime.session_factory() as session:
        value = (
            await session.execute(
                text(
                    "SELECT cap_amount FROM budget_accounts WHERE venture_id = :id AND kind = 'usd'"
                ),
                {"id": UUID(venture_id)},
            )
        ).scalar_one()
    return Decimal(value)
