"""Async SQLAlchemy engine helpers."""

from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

ROOT = Path(__file__).resolve().parents[2]


def make_engine(database_url: str) -> AsyncEngine:
    # Neon’s pooler is PgBouncer in transaction mode, which rejects prepared statements.
    pooled = "-pooler" in database_url
    connect_args: dict[str, object] = {"prepare_threshold": None} if pooled else {}
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5 if pooled else 10,
        max_overflow=0 if pooled else 20,
        connect_args=connect_args,
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def session_scope(factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        yield session
