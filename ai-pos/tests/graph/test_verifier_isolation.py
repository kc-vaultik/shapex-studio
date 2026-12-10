"""Builder and verifier do not share the hidden rubric."""

from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from aipos.agents.rubric import DEFAULT_HIDDEN_RUBRIC
from aipos.runtime import AppRuntime

BUILDER_SOURCE = Path(__file__).resolve().parents[2] / "src" / "aipos" / "agents" / "builder.py"


async def test_hidden_rubric_is_absent_from_builder_messages(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    created = await client.post(
        "/ventures",
        json={
            "name": "Isolation",
            "venture_type": "saas",
            "bucket": "experiment",
            "thesis": "Check that the builder cannot see the rubric.",
            "budgets": {"usd": "5", "cash_cents": 0, "operator_hours": "2", "tokens": 1000},
        },
    )
    assert created.status_code == 201, created.text
    venture_id = created.json()["id"]
    work = await client.post(
        "/work-items",
        json={
            "venture_id": venture_id,
            "objective": "Write a short offer",
            "estimated_usd": "1",
            "estimated_tokens": 100,
            "public_acceptance_criteria": ["lists assumptions"],
            "proposed_action": "none",
        },
    )
    assert work.status_code == 201, work.text
    body = work.text
    assert DEFAULT_HIDDEN_RUBRIC not in body
    assert "HIDDEN_RUBRIC::do-not-leak-7f3a" not in BUILDER_SOURCE.read_text(encoding="utf-8")
    async with runtime.session_factory() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT agent_name, input_messages::text FROM agent_runs WHERE work_item_id = :id"
                ),
                {"id": work.json()["id"]},
            )
        ).all()
    by_agent = {name: messages for name, messages in rows}
    assert "builder" in by_agent and "verifier" in by_agent
    assert "HIDDEN_RUBRIC::do-not-leak-7f3a" not in by_agent["builder"]
    assert "refute this" in by_agent["verifier"]
    assert "HIDDEN_RUBRIC::do-not-leak-7f3a" in by_agent["verifier"]


@pytest.mark.phase2
async def test_verifier_failure_rebuilds_once_then_fails(
    client: AsyncClient, runtime: AppRuntime
) -> None:
    """Days 31–60 behavior, implemented because the graph already owns the retry edge."""
    created = await client.post(
        "/ventures",
        json={
            "name": "Retry",
            "venture_type": "saas",
            "bucket": "experiment",
            "thesis": "One rebuild then stop.",
            "budgets": {"usd": "5", "cash_cents": 0, "operator_hours": "2", "tokens": 1000},
        },
    )
    venture_id = created.json()["id"]
    work = await client.post(
        "/work-items",
        json={
            "venture_id": venture_id,
            "objective": "Fail the rubric twice",
            "estimated_usd": "1",
            "estimated_tokens": 100,
            "public_acceptance_criteria": ["lists assumptions"],
            "proposed_action": "none",
            "max_rev": 1,
            "verifier_should_fail_times": 2,
        },
    )
    assert work.status_code == 201, work.text
    assert work.json()["status"] == "failed"
    async with runtime.session_factory() as session:
        builders = (
            await session.execute(
                text(
                    "SELECT count(*) FROM agent_runs WHERE work_item_id = :id AND agent_name = 'builder'"
                ),
                {"id": work.json()["id"]},
            )
        ).scalar_one()
        verifiers = (
            await session.execute(
                text(
                    "SELECT count(*) FROM agent_runs WHERE work_item_id = :id AND agent_name = 'verifier'"
                ),
                {"id": work.json()["id"]},
            )
        ).scalar_one()
    assert builders == 2
    assert verifiers == 2
