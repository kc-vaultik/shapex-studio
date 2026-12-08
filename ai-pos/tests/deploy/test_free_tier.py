"""Neon URL rewrite, external schedule triggers, and the Gemini free path."""

import asyncio

import httpx
import pytest
from httpx import AsyncClient

from aipos.agents.live_llm import GEMINI_BASE, GEMINI_MODEL, LiveChatModel, _chat_url
from aipos.config import load_settings
from aipos.errors import DomainError
from aipos.postgres_urls import app_database_url, checkpoint_url, migration_url, to_direct

POOLED = "postgresql://user:secret@ep-abc-pooler.us-east-1.aws.neon.tech/neondb"
DIRECT = "postgresql://user:secret@ep-abc.us-east-1.aws.neon.tech/neondb"


def test_local_urls_are_not_rewritten() -> None:
    raw = "postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos"
    assert app_database_url(raw) == raw
    assert to_direct("postgresql://aipos:aipos@127.0.0.1:5432/aipos") == (
        "postgresql://aipos:aipos@127.0.0.1:5432/aipos"
    )


def test_neon_direct_strips_the_pooler_and_requires_ssl(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIPOS_DIRECT_URL", DIRECT)
    monkeypatch.setenv("DATABASE_URL", POOLED)
    monkeypatch.setenv("AIPOS_CHECKPOINT_URL", POOLED)
    migrated = migration_url()
    checkpoint = checkpoint_url(POOLED)
    assert migrated.startswith("postgresql+psycopg://")
    assert "-pooler" not in migrated
    assert "sslmode=require" in migrated
    assert checkpoint.startswith("postgresql://")
    assert "-pooler" not in checkpoint
    assert "sslmode=require" in checkpoint
    pooled_app = app_database_url(POOLED)
    assert "-pooler" in pooled_app
    assert "sslmode=require" in pooled_app


def test_prod_free_path_defaults_to_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos")
    monkeypatch.delenv("AIPOS_DIRECT_URL", raising=False)
    monkeypatch.delenv("AIPOS_CHECKPOINT_URL", raising=False)
    monkeypatch.delenv("AIPOS_LLM_PROVIDER", raising=False)
    monkeypatch.delenv("AIPOS_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AIPOS_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AIPOS_GROQ_API_KEY", raising=False)
    monkeypatch.delenv("AIPOS_LLM_API_KEY", raising=False)
    monkeypatch.setenv("AIPOS_ENV", "prod")
    monkeypatch.setenv("AIPOS_FAKE_LLM", "0")
    monkeypatch.setenv("AIPOS_API_KEY", "x" * 32)
    monkeypatch.setenv("AIPOS_GEMINI_API_KEY", "gemini-test")
    monkeypatch.setenv("AIPOS_SCHEDULER", "external")
    settings = load_settings()
    assert settings.llm_provider == "gemini"
    assert settings.scheduler == "external"
    assert settings.runs_inline_scheduler is False
    assert _chat_url("gemini", "") == GEMINI_BASE.rstrip("/") + "/chat/completions"
    assert GEMINI_MODEL == "gemini-3.8-flash"


async def test_rate_limit_backs_off_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "rate"})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3},
            },
        )

    async def no_sleep(_seconds: float) -> None:
        return None

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        model = LiveChatModel(
            "gemini",
            "key",
            GEMINI_MODEL,
            base_url="https://example.test/v1",
            client=client,
            sleeper=no_sleep,
        )
        completion = await model.acomplete(
            agent="builder", messages=[{"role": "user", "content": "hi"}]
        )
    assert completion.content["text"] == "ok"
    assert calls["n"] == 2


async def test_rate_limit_gives_up_after_the_queue_of_retries() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "0"}, json={"error": "rate"})

    async def no_sleep(_seconds: float) -> None:
        return None

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        model = LiveChatModel(
            "gemini",
            "key",
            GEMINI_MODEL,
            base_url="https://example.test/v1",
            client=client,
            sleeper=no_sleep,
        )
        with pytest.raises(DomainError) as caught:
            await model.acomplete(agent="builder", messages=[{"role": "user", "content": "hi"}])
    assert caught.value.code == "RATE_LIMITED"


async def test_live_calls_are_queued_one_at_a_time() -> None:
    state = {"open": 0, "max": 0}

    async def handler(_request: httpx.Request) -> httpx.Response:
        state["open"] += 1
        state["max"] = max(state["max"], state["open"])
        await asyncio.sleep(0.05)
        state["open"] -= 1
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        model = LiveChatModel(
            "openai_compatible",
            "key",
            "some-model",
            base_url="https://example.test/v1",
            client=client,
        )
        await asyncio.gather(
            model.acomplete(agent="builder", messages=[{"role": "user", "content": "a"}]),
            model.acomplete(agent="builder", messages=[{"role": "user", "content": "b"}]),
        )
    assert state["max"] == 1


async def test_schedule_triggers_are_idempotent(client: AsyncClient) -> None:
    created = await client.post(
        "/ventures",
        json={
            "name": "Schedule unit",
            "venture_type": "saas",
            "bucket": "experiment",
            "thesis": "A unit whose loop is triggered by the external cron.",
            "budgets": {"usd": "0", "cash_cents": 0, "operator_hours": "0", "tokens": 0},
        },
    )
    assert created.status_code == 201, created.text
    venture_id = created.json()["id"]
    cadence = await client.post(f"/ventures/{venture_id}/cadence", json={"cadence": "daily"})
    assert cadence.status_code == 200, cadence.text
    first = await client.post("/schedule/daily")
    assert first.status_code == 200, first.text
    assert first.json()["skipped"] == 0
    assert [row["loop"] for row in first.json()["ran"]] == ["daily"]
    second = await client.post("/schedule/daily")
    assert second.status_code == 200, second.text
    assert second.json()["ran"] == []
    assert second.json()["skipped"] == 1
    weekly = await client.post("/schedule/weekly")
    assert weekly.status_code == 200, weekly.text
    assert [row["loop"] for row in weekly.json()["ran"]] == ["allocation"]
    repeat = await client.post("/schedule/weekly")
    assert repeat.json()["ran"] == []
    assert repeat.json()["skipped"] == 1


def test_schedule_cron_script_retries() -> None:
    script = (
        __import__("pathlib").Path(__file__).resolve().parents[2] / "scripts" / "schedule_cron.sh"
    )
    text = script.read_text(encoding="utf-8")
    assert "schedule/daily" not in text
    assert "/schedule/${kind}" in text
    assert "502" not in text or "attempt" in text
    assert "AIPOS_API_KEY" in text
    assert "AIPOS_API_URL" in text
