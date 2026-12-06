"""Days 1–30 acceptance tests. Names follow ARCHITECTURE.md §17."""

import os
import re
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from alembic import command
from alembic.config import Config
from httpx import AsyncClient
from sqlalchemy import text

from aipos.errors import LiveTradeDenied
from aipos.gateway.policy import AgentIdentity, VentureContext, usd_estimate
from aipos.observability.tracing import MEMORY
from aipos.runtime import AppRuntime

ROOT = Path(__file__).resolve().parents[2]

SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"sk-ant-[A-Za-z0-9]{10,}"),
    re.compile(r"sk-proj-[A-Za-z0-9]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
)
SKIP_DIRS = {
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "var",
    ".ruff_cache",
    "node_modules",
    ".next",
    "playwright-report",
    "test-results",
}


async def _venture(client: AsyncClient, *, usd: str = "20", bucket: str = "experiment") -> str:
    response = await client.post(
        "/ventures",
        json={
            "name": "Acceptance venture",
            "venture_type": "consulting",
            "bucket": bucket,
            "thesis": "A consulting offer used by the acceptance suite.",
            "budgets": {"usd": usd, "cash_cents": 0, "operator_hours": "8", "tokens": 100000},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _work(client: AsyncClient, venture_id: str, **overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "venture_id": venture_id,
        "objective": "Draft the offer",
        "estimated_usd": "1",
        "estimated_tokens": 1000,
        "public_acceptance_criteria": ["lists assumptions"],
        "proposed_action": "none",
    }
    body.update(overrides)
    response = await client.post("/work-items", json=body)
    assert response.status_code == 201, response.text
    return response.json()


async def test_compose_health_ready_alembic_and_no_secrets(client: AsyncClient) -> None:
    """docker compose services are declared; /health and /ready pass; Alembic upgrade is idempotent; no secrets."""
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name in ("api", "worker", "postgres", "phoenix"):
        assert name in compose["services"]
        assert "healthcheck" in compose["services"][name]

    health = await client.get("/health")
    ready = await client.get("/ready")
    assert health.status_code == 200 and health.json()["status"] == "ok"
    assert ready.status_code == 200 and ready.json()["status"] == "ready"

    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")

    offenders: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == ".env" or path.name.endswith(".pem"):
            offenders.append(str(path))
            continue
        if path.suffix in {".png", ".pyc"}:
            continue
        try:
            text_value = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text_value):
                offenders.append(f"{path}: {pattern.pattern}")
    assert offenders == []


async def test_illegal_stage_skip_rejected(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    response = await client.post(
        f"/ventures/{venture_id}/stage-transitions",
        json={"to_stage": "scale", "reason": "skip the gates", "operator_confirmed": True},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "ILLEGAL_STAGE_TRANSITION"
    assert body["details"]["from"] == "idea"
    assert body["details"]["to"] == "scale"


async def test_work_item_without_budget_headroom_makes_no_model_calls(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    venture_id = await _venture(client, usd="1")
    before = len(runtime.fake_model.calls)
    response = await client.post(
        "/work-items",
        json={
            "venture_id": venture_id,
            "objective": "Spend more than the cap",
            "estimated_usd": "5",
            "estimated_tokens": 100,
            "public_acceptance_criteria": ["lists assumptions"],
        },
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "BUDGET_EXCEEDED"
    assert "message" in body and "details" in body
    assert len(runtime.fake_model.calls) == before


async def test_concurrent_reserve_does_not_overspend(
    runtime: AppRuntime, client: AsyncClient
) -> None:
    import asyncio
    from uuid import uuid4

    venture_id = UUID(await _venture(client, usd="100", bucket="core"))
    identity = AgentIdentity(
        agent_name="control_plane",
        run_id=uuid4(),
        venture_id=venture_id,
        operator_id=UUID("00000000-0000-4000-8000-000000000001"),
    )
    venture = VentureContext(
        venture_id=venture_id, stage="scale", venture_type="consulting", bucket="core"
    )
    barrier = asyncio.Barrier(2)

    async def attempt(index: int) -> object:
        async with runtime.session_factory() as session:
            async with session.begin():
                await barrier.wait()
                return await runtime.gateway.invoke(
                    session,
                    identity=identity,
                    venture=venture,
                    tool_name="metered_work",
                    args={"index": index},
                    estimate=usd_estimate(Decimal("60")),
                    approval=None,
                    idempotency_key=f"race-{index}-{uuid4()}",
                    work_item_id=None,
                )

    results = await asyncio.gather(attempt(1), attempt(2), return_exceptions=True)
    successes = [item for item in results if not isinstance(item, Exception)]
    failures = [item for item in results if isinstance(item, Exception)]
    assert len(successes) == 1
    assert len(failures) == 1
    async with runtime.session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT cap_amount, committed_amount, reserved_amount FROM budget_accounts "
                    "WHERE venture_id = :id AND kind = 'usd'"
                ),
                {"id": venture_id},
            )
        ).one()
    cap, committed, reserved = row
    assert committed + reserved <= cap
    assert committed == Decimal("60.000000")
    async with runtime.session_factory() as session:
        calls = (
            await session.execute(
                text(
                    "SELECT count(*) FROM tool_invocations WHERE venture_id = :id AND tool_name = 'metered_work'"
                ),
                {"id": venture_id},
            )
        ).scalar_one()
    assert calls == 1


async def test_send_or_spend_interrupt_reject_approve_and_resume_once(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    venture_id = await _venture(client, usd="100", bucket="core")

    send = await _work(
        client,
        venture_id,
        objective="Email the client",
        proposed_action="send_external_message",
        action_args={"to": "ada@example.com", "body": "hello"},
    )
    assert send["status"] == "awaiting_approval"
    assert await _tool_count(runtime, str(send["id"]), "send_external_message") == 0
    approvals = await client.get("/approvals")
    pending = [
        row
        for row in approvals.json()
        if row["work_item_id"] == send["id"] and row["status"] == "pending"
    ]
    assert len(pending) == 1
    rejected = await client.post(
        f"/approvals/{pending[0]['id']}/decision", json={"decision": "reject", "reason": "no"}
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "failed"
    assert await _tool_count(runtime, str(send["id"]), "send_external_message") == 0

    spend = await _work(
        client,
        venture_id,
        objective="Register a domain",
        proposed_action="spend_cash",
        action_args={"usd": "10"},
    )
    assert spend["status"] == "awaiting_approval"
    assert await _tool_count(runtime, str(spend["id"]), "spend_cash") == 0
    approvals = await client.get("/approvals")
    pending = [
        row
        for row in approvals.json()
        if row["work_item_id"] == spend["id"] and row["status"] == "pending"
    ]
    assert len(pending) == 1
    # Crash the worker between interrupt and resume: new checkpointer connection, same rows.
    await runtime.restart_checkpointer()
    approved = await client.post(
        f"/approvals/{pending[0]['id']}/decision", json={"decision": "approve", "reason": "yes"}
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "completing"
    assert await _tool_count(runtime, str(spend["id"]), "spend_cash") == 1
    again = await client.post(
        f"/approvals/{pending[0]['id']}/decision", json={"decision": "approve", "reason": "yes"}
    )
    assert again.status_code == 409
    assert await _tool_count(runtime, str(spend["id"]), "spend_cash") == 1


async def test_invalid_handoff_rejects_receiver_records_diff_and_rolls_back(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    venture_id = await _venture(client)
    before = len(runtime.fake_model.calls)
    item = await _work(client, venture_id, objective="Broken handoff", force_invalid_handoff=True)
    assert item["status"] == "rolled_back"
    assert len(runtime.fake_model.calls) == before
    assert await _agent_count(runtime, str(item["id"]), "builder") == 0
    async with runtime.session_factory() as session:
        event = (
            await session.execute(
                text(
                    "SELECT status, name, sent_payload->>'context' FROM handoff_events WHERE work_item_id = :id"
                ),
                {"id": item["id"]},
            )
        ).one()
    assert event[0] == "rejected"
    assert event[1] == "handoff.control_plane.builder"
    assert event[2] is None
    snap = await runtime.graph.aget_state({"configurable": {"thread_id": item["thread_id"]}})
    assert snap.values.get("last_valid_node") == "reserve_feasible_set"
    assert snap.values.get("rolled_back") is True
    assert snap.values.get("restored_checkpoint_id")
    assert snap.values.get("builder_output") is None


async def test_completion_without_ack_is_not_done_and_replan_fails(
    client: AsyncClient,
) -> None:
    venture_id = await _venture(client, usd="10")
    item = await _work(client, venture_id, objective="Finish the draft", estimated_usd="10")
    assert item["status"] == "completing"
    assert item["receipt_acknowledged"] is False
    assert item["status"] != "done"
    replan = await client.post(f"/work-items/{item['id']}/replan")
    assert replan.status_code == 409
    assert replan.json()["code"] == "ACK_REQUIRED"
    blocked = await client.post(
        "/work-items",
        json={
            "venture_id": venture_id,
            "objective": "Treat the hold as free capacity",
            "estimated_usd": "1",
            "estimated_tokens": 10,
            "public_acceptance_criteria": ["lists assumptions"],
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "BUDGET_EXCEEDED"
    acked = await client.post(f"/work-items/{item['id']}/ack")
    assert acked.status_code == 200
    assert acked.json()["status"] == "done"
    assert acked.json()["receipt_acknowledged"] is True
    still = await client.post(f"/work-items/{item['id']}/replan")
    assert still.status_code == 409
    assert still.json()["code"] == "ALREADY_DONE"


async def test_kill_criterion_four_parts_and_non_builder_owner(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    missing = await client.post(
        f"/ventures/{venture_id}/kill-criteria", json={"threshold": "10 users"}
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "KILL_CRITERION_INVALID"
    builder = await client.post(
        f"/ventures/{venture_id}/kill-criteria",
        json={
            "threshold": "10 paying users",
            "measurement": {"method": "count", "ledger_selector": "metrics.paying_users"},
            "deadline": "2026-06-01T00:00:00+00:00",
            "owner_role": "builder",
        },
    )
    assert builder.status_code == 422
    assert builder.json()["code"] == "KILL_CRITERION_INVALID"
    created = await client.post(
        f"/ventures/{venture_id}/kill-criteria",
        json={
            "threshold": "10 paying users",
            "measurement": {"method": "count", "ledger_selector": "metrics.paying_users"},
            "deadline": "2026-06-01T00:00:00+00:00",
            "owner_role": "verifier",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["owner_role"] == "verifier"
    assert body["threshold"] == "10 paying users"
    assert body["measurement"]["method"] == "count"
    assert body["deadline"].startswith("2026-06-01")


async def test_claim_and_ledger_require_provenance(client: AsyncClient) -> None:
    venture_id = await _venture(client)
    claim = await client.post(
        f"/ventures/{venture_id}/claims",
        json={
            "statement": "Ten people asked for this.",
            "fetched_at": "2026-12-01T00:00:00+00:00",
            "method": "interview",
            "confidence": "0.8",
        },
    )
    assert claim.status_code == 422
    assert claim.json()["details"]["field"] == "source"
    ledger = await client.post(
        f"/ventures/{venture_id}/ledger-entries",
        json={
            "metric": "interviews",
            "value": "10",
            "unit": "count",
            "source": "notes",
            "fetched_at": "2026-12-01T00:00:00+00:00",
            "confidence": "1",
        },
    )
    assert ledger.status_code == 422
    assert ledger.json()["details"]["field"] == "method"
    ok = await client.post(
        f"/ventures/{venture_id}/claims",
        json={
            "statement": "Ten people asked for this.",
            "source": "operator notes 2026-12-01",
            "fetched_at": "2026-12-01T00:00:00+00:00",
            "method": "interview",
            "confidence": "0.8",
        },
    )
    assert ok.status_code == 201, ok.text


async def test_live_trade_tools_not_registerable(runtime: AppRuntime) -> None:
    for name in ("live_trade", "place_order", "broker.place_order", "execute_live_trade"):
        with pytest.raises(LiveTradeDenied):
            runtime.registry.register(name, "live_trade", _noop)
    with pytest.raises(LiveTradeDenied):
        runtime.registry.register("stripe.charge", "production_payment", _noop)


async def test_traces_carry_venture_id_cost_events_match_usage_and_no_live_apis(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    from aipos.agents.fake_llm import FakeChatModel, LiveProviderDisabled, build_chat_model

    venture_id = await _venture(client)
    item = await _work(client, venture_id, objective="Record cost")
    assert item["status"] == "completing"
    assert item["trace_id"]
    spans = [
        span
        for span in MEMORY.get_finished_spans()
        if span.attributes and span.attributes.get("venture.id") == venture_id
    ]
    assert spans, "expected at least one span carrying venture.id"
    assert any(span.name == "invoke_workflow" for span in spans)
    assert any(span.name.startswith("handoff.") for span in spans)
    trace_file = Path(runtime.settings.trace_file)
    exported = trace_file.read_text(encoding="utf-8")
    assert venture_id in exported

    usage_in = (
        runtime.fake_model.peek_usage("builder").input_tokens
        + runtime.fake_model.peek_usage("verifier").input_tokens
    )
    usage_out = (
        runtime.fake_model.peek_usage("builder").output_tokens
        + runtime.fake_model.peek_usage("verifier").output_tokens
    )
    async with runtime.session_factory() as session:
        row = (
            await session.execute(
                text(
                    "SELECT COALESCE(sum(input_tokens), 0), COALESCE(sum(output_tokens), 0), COALESCE(sum(usd), 0) "
                    "FROM cost_events WHERE work_item_id = :id"
                ),
                {"id": item["id"]},
            )
        ).one()
    assert int(row[0]) == usage_in
    assert int(row[1]) == usage_out
    assert row[2] > 0
    assert isinstance(runtime.fake_model, FakeChatModel)
    assert os.environ.get("AIPOS_FAKE_LLM", "1") == "1"
    with pytest.raises(LiveProviderDisabled):
        build_chat_model(fake_llm=False)


async def _tool_count(runtime: AppRuntime, work_item_id: str, tool_name: str) -> int:
    async with runtime.session_factory() as session:
        return int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM tool_invocations WHERE work_item_id = :id AND tool_name = :tool"
                    ),
                    {"id": work_item_id, "tool": tool_name},
                )
            ).scalar_one()
        )


async def _agent_count(runtime: AppRuntime, work_item_id: str, agent_name: str) -> int:
    async with runtime.session_factory() as session:
        return int(
            (
                await session.execute(
                    text(
                        "SELECT count(*) FROM agent_runs WHERE work_item_id = :id AND agent_name = :agent"
                    ),
                    {"id": work_item_id, "agent": agent_name},
                )
            ).scalar_one()
        )


async def _noop(_args: dict[str, object]) -> dict[str, object]:
    return {"ok": True}
