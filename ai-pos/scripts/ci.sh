#!/bin/sh
# Documented local/CI command for Days 1–30.
set -eu
cd "$(dirname "$0")/.."
export DATABASE_URL="${DATABASE_URL:-postgresql+psycopg://aipos:aipos@127.0.0.1:5432/aipos_test}"
export AIPOS_CHECKPOINT_URL="${AIPOS_CHECKPOINT_URL:-postgresql://aipos:aipos@127.0.0.1:5432/aipos_test}"
export AIPOS_API_KEY="${AIPOS_API_KEY:-test-key}"
export AIPOS_ENV="${AIPOS_ENV:-dev}"
export AIPOS_FAKE_LLM="${AIPOS_FAKE_LLM:-1}"
export AIPOS_RUN_INLINE="${AIPOS_RUN_INLINE:-1}"
export AIPOS_TRACE_FILE="${AIPOS_TRACE_FILE:-/tmp/aipos-test-traces.jsonl}"
uv run ruff check src packages apps tests
uv run ruff format --check src packages apps tests
uv run mypy --strict packages/contracts
uv run pytest
