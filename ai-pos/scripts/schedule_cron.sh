#!/bin/sh
# Wake a sleeping Render free instance and trigger one schedule endpoint.
# 502/503/504 and connection failures are cold starts. A 200 is success even
# when every venture was already run for this period.
set -eu

kind="${1:-}"
if [ "$kind" != "daily" ] && [ "$kind" != "weekly" ]; then
  echo "usage: schedule_cron.sh daily|weekly" >&2
  exit 2
fi
if [ -z "${AIPOS_API_URL:-}" ] || [ -z "${AIPOS_API_KEY:-}" ]; then
  echo "AIPOS_API_URL and AIPOS_API_KEY are required" >&2
  exit 2
fi

url="${AIPOS_API_URL%/}/schedule/${kind}"
attempt=0
while [ "$attempt" -lt 8 ]; do
  attempt=$((attempt + 1))
  code="$(curl --silent --show-error --output /tmp/aipos-schedule.json --write-out "%{http_code}" \
    --connect-timeout 20 --max-time 180 \
    --request POST \
    --header "X-API-Key: ${AIPOS_API_KEY}" \
    --header "Content-Type: application/json" \
    --data "{}" \
    "$url" || true)"
  if [ "$code" = "200" ]; then
    cat /tmp/aipos-schedule.json
    echo
    exit 0
  fi
  echo "attempt ${attempt}: HTTP ${code:-000}; waiting for the free instance to wake" >&2
  sleep 15
done

echo "schedule ${kind} did not return 200" >&2
cat /tmp/aipos-schedule.json >&2 || true
exit 1
