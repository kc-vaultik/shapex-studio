#!/bin/sh
set -eu
cd /opt/ai-pos
uv run --no-dev alembic upgrade head
exec uv run --no-dev "$@"
