"""Postgres-backed fixtures. LLM and outbound tools stay fake."""

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos_test")
os.environ.setdefault("AIPOS_CHECKPOINT_URL", "postgresql://aipos:aipos@127.0.0.1:5432/aipos_test")
os.environ.setdefault("AIPOS_API_KEY", "test-key")
os.environ.setdefault("AIPOS_ENV", "dev")
os.environ.setdefault("AIPOS_FAKE_LLM", "1")
os.environ.setdefault("AIPOS_RUN_INLINE", "1")
os.environ.setdefault("AIPOS_TRACE_FILE", "/tmp/aipos-test-traces.jsonl")
os.environ.setdefault("AIPOS_OTLP_ENDPOINT", "")
os.environ["AIPOS_SEED_DEMO"] = "0"
os.environ["AIPOS_REGISTRY_FILE"] = ""

from app.main import app  # noqa: E402

from aipos.ledger.orm import Base  # noqa: E402
from aipos.ledger.seed import seed  # noqa: E402
from aipos.observability.tracing import MEMORY  # noqa: E402
from aipos.portfolio import Portfolio  # noqa: E402
from aipos.runtime import AppRuntime  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
API_KEY = os.environ["AIPOS_API_KEY"]


def upgrade_head() -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    command.upgrade(cfg, "head")


@pytest_asyncio.fixture(scope="session")
async def runtime() -> AsyncIterator[AppRuntime]:
    upgrade_head()
    rt = await AppRuntime.open()
    app.state.runtime = rt
    app.state.portfolio = Portfolio(rt)
    yield rt
    await rt.aclose()


@pytest_asyncio.fixture(autouse=True)
async def clean_database(runtime: AppRuntime) -> AsyncIterator[None]:
    table_names = ", ".join(f'"{name}"' for name in Base.metadata.tables)
    async with runtime.engine.begin() as connection:
        await connection.execute(text(f"TRUNCATE {table_names} RESTART IDENTITY CASCADE"))
    async with runtime.session_factory() as session:
        async with session.begin():
            await seed(session, runtime.settings)
    runtime.fake_model.calls.clear()
    runtime.registry.calls.clear()
    MEMORY.clear()
    trace_file = Path(runtime.settings.trace_file)
    if trace_file.exists():
        trace_file.write_text("", encoding="utf-8")
    yield


@pytest_asyncio.fixture
async def client(runtime: AppRuntime) -> AsyncIterator[AsyncClient]:
    app.state.runtime = runtime
    app.state.portfolio = Portfolio(runtime)
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers={"X-API-Key": API_KEY}
    ) as http:
        yield http
