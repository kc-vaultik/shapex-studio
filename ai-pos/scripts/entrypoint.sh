#!/bin/sh
set -eu
cd /opt/ai-pos
uv run --no-dev alembic upgrade head
# Render sets PORT. The image CMD is uvicorn on 8000; honor PORT when it is set.
if [ "${1:-}" = "uvicorn" ]; then
  exec uv run --no-dev uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
fi
exec uv run --no-dev "$@"
