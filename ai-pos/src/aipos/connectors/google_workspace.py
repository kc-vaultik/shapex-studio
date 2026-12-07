"""Gmail and Sheets. OAuth refresh is used only when client id, secret, and refresh token exist."""

from datetime import UTC, datetime
from decimal import Decimal

import httpx

from aipos.connectors.base import ConnectorResult, FactDraft


def _google_ready(settings: object) -> bool:
    return all(
        getattr(settings, name, "")
        for name in ("google_client_id", "google_client_secret", "google_refresh_token")
    )


class GoogleConnector:
    """One connector name in status lists. Spec selects gmail and/or sheets."""

    name = "google"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        if not _google_ready(settings):
            return False
        return bool(spec.get("gmail") or spec.get("sheets"))

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "Google OAuth refresh token is missing", [])
        own = self._client is None
        client = self._client or httpx.AsyncClient(timeout=20)
        now = datetime.now(UTC)
        facts: list[FactDraft] = []
        try:
            token = await _refresh(client, settings)
            gmail = spec.get("gmail")
            if isinstance(gmail, dict) and gmail.get("query"):
                query = str(gmail["query"])
                response = await client.get(
                    "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                    params={"q": query, "maxResults": "50"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                messages = response.json().get("messages") or []
                facts.append(
                    FactDraft(
                        "gmail_matches",
                        Decimal(len(messages)),
                        "count",
                        "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                        "gmail_list",
                        Decimal("0.8"),
                        now,
                    )
                )
            sheets = spec.get("sheets")
            if isinstance(sheets, dict) and sheets.get("spreadsheet_id"):
                sheet_id = str(sheets["spreadsheet_id"])
                cell_range = str(sheets.get("range") or "Metrics!A:C")
                url = (
                    f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{cell_range}"
                )
                response = await client.get(url, headers={"Authorization": f"Bearer {token}"})
                response.raise_for_status()
                rows = response.json().get("values") or []
                for row in rows[1:]:
                    if len(row) < 2:
                        continue
                    facts.append(
                        FactDraft(
                            str(row[0]),
                            Decimal(str(row[1])),
                            str(row[2]) if len(row) > 2 else "count",
                            url,
                            "sheets_values",
                            Decimal("0.9"),
                            now,
                        )
                    )
        finally:
            if own:
                await client.aclose()
        return ConnectorResult("ok", "google", facts)


async def _refresh(client: httpx.AsyncClient, settings: object) -> str:
    response = await client.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": settings.google_refresh_token,
            "grant_type": "refresh_token",
        },
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("Google token response had no access_token")
    return token
