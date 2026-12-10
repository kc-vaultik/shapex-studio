"""GitHub repo activity. Requires AIPOS_GITHUB_TOKEN. No token means no facts."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx

from aipos.connectors.base import ConnectorResult, FactDraft


class GitHubConnector:
    name = "github"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        token = str(getattr(settings, "github_token", "") or "")
        repos = spec.get("repos")
        return bool(token) and isinstance(repos, list) and len(repos) > 0

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "GitHub token or repo list is missing", [])
        token = str(getattr(settings, "github_token", ""))
        repos = [str(item) for item in spec.get("repos", []) if isinstance(item, str)]
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "aipos",
        }
        facts: list[FactDraft] = []
        own_client = self._client is None
        client = self._client or httpx.AsyncClient(timeout=20)
        try:
            for repo in repos:
                facts.extend(await _repo_facts(client, headers, repo))
        finally:
            if own_client:
                await client.aclose()
        return ConnectorResult("ok", f"{len(repos)} repos", facts)


async def _repo_facts(
    client: httpx.AsyncClient, headers: dict[str, str], repo: str
) -> list[FactDraft]:
    now = datetime.now(UTC)
    base = f"https://api.github.com/repos/{repo}"
    repo_resp = await client.get(base, headers=headers)
    repo_resp.raise_for_status()
    body = repo_resp.json()
    facts = [
        _fact("open_issues", body.get("open_issues_count", 0), "count", base, "github_repo", now),
    ]
    pushed = body.get("pushed_at")
    if isinstance(pushed, str):
        pushed_at = datetime.fromisoformat(pushed.replace("Z", "+00:00"))
        days = Decimal(str(round((now - pushed_at).total_seconds() / 86400, 3)))
        facts.append(_fact("days_since_push", days, "days", base, "github_repo", now))
    pulls = await client.get(f"{base}/pulls?state=open&per_page=100", headers=headers)
    pulls.raise_for_status()
    facts.append(
        _fact(
            "open_pull_requests", len(pulls.json()), "count", f"{base}/pulls", "github_pulls", now
        )
    )
    runs = await client.get(f"{base}/actions/runs?per_page=1", headers=headers)
    runs.raise_for_status()
    run_rows = runs.json().get("workflow_runs") or []
    conclusion = run_rows[0].get("conclusion") if run_rows else None
    ci = Decimal("1") if conclusion == "success" else Decimal("0")
    facts.append(
        _fact(
            "ci_passing", ci, "bool", f"{base}/actions/runs", "github_actions", now, Decimal("0.9")
        )
    )
    return facts


def _fact(
    metric: str,
    value: Any,
    unit: str,
    source: str,
    method: str,
    fetched_at: datetime,
    confidence: Decimal = Decimal("1"),
) -> FactDraft:
    return FactDraft(
        metric=metric,
        value=Decimal(str(value)),
        unit=unit,
        source=source,
        method=method,
        confidence=confidence,
        fetched_at=fetched_at,
    )


class GitHubAppConnector:
    """Install counts come from App webhooks. This process does not subscribe to them."""

    name = "github_app"

    def applies(self, spec: dict[str, object]) -> bool:
        return bool(spec.get("enabled"))

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.applies(spec):
            return ConnectorResult(
                "not_connected", "GitHub App is not configured for this unit", []
            )
        app_id = str(getattr(settings, "github_app_id", "") or "")
        private_key = str(getattr(settings, "github_app_private_key", "") or "")
        if not app_id or not private_key:
            return ConnectorResult("not_connected", "GitHub App id and private key are not set", [])
        return ConnectorResult(
            "not_connected",
            "GitHub App install webhooks are not subscribed in AI-POS",
            [],
        )
