"""Neon connection strings. Pooled for the app, direct for migrations and checkpoints.

Neon rejects non-SSL sessions. PgBouncer (the `-pooler` host) is transaction mode, so
Alembic and the LangGraph checkpointer, which need a real session, use the direct host.
"""

import os
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


def app_database_url(url: str) -> str:
    """SQLAlchemy URL. Keeps a Neon pooler host and adds sslmode when the host is Neon."""
    return _to_sqlalchemy(_ensure_ssl(url))


def migration_url() -> str:
    """Direct SQLAlchemy URL for Alembic. A pooled DATABASE_URL is rewritten."""
    raw = os.getenv("AIPOS_DIRECT_URL") or os.getenv("DATABASE_URL") or ""
    if not raw:
        return raw
    return _to_sqlalchemy(to_direct(raw))


def checkpoint_url(database_url: str) -> str:
    """libpq URL for AsyncPostgresSaver. AIPOS_DIRECT_URL wins over a pooled checkpoint URL."""
    direct = os.getenv("AIPOS_DIRECT_URL", "").strip()
    explicit = os.getenv("AIPOS_CHECKPOINT_URL", "").strip()
    raw = direct or explicit or database_url
    return _to_libpq(to_direct(raw))


def to_direct(url: str) -> str:
    """Drop Neon's `-pooler` host suffix and require SSL on neon.tech."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if "-pooler" in host:
        direct_host = host.replace("-pooler", "", 1)
        netloc = parsed.netloc.replace(host, direct_host, 1)
        url = urlunparse(parsed._replace(netloc=netloc))
    return _ensure_ssl(url)


def _ensure_ssl(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if "neon.tech" not in host:
        return url
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "sslmode" not in query:
        query["sslmode"] = "require"
    return urlunparse(parsed._replace(query=urlencode(query)))


def _to_sqlalchemy(url: str) -> str:
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _to_libpq(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)
