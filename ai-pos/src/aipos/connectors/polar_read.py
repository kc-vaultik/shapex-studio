"""Read-only Polar orders for this unit. A missing token writes nothing."""

from datetime import UTC, datetime
from decimal import Decimal

import httpx

from aipos.connectors.base import ConnectorResult, FactDraft


class PolarConnector:
    name = "polar"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def applies(self, spec: dict[str, object]) -> bool:
        return bool(spec.get("enabled"))

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        return self.applies(spec) and bool(getattr(settings, "polar_access_token", "") or "")

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "Polar access token is missing", [])
        token = str(getattr(settings, "polar_access_token", ""))
        own = self._client is None
        client = self._client or httpx.AsyncClient(timeout=20)
        now = datetime.now(UTC)
        try:
            response = await client.get(
                "https://api.polar.sh/v1/orders/",
                params={"status": "paid", "limit": "100", "page": "1"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Polar-Version": "2026-10",
                },
            )
            response.raise_for_status()
            payload = response.json()
        finally:
            if own:
                await client.aclose()
        items = payload.get("items")
        pagination = (
            payload.get("pagination") if isinstance(payload.get("pagination"), dict) else {}
        )
        if not isinstance(items, list):
            return ConnectorResult("error", "Polar orders response has no items list", [])
        max_page = pagination.get("max_page")
        if isinstance(max_page, int) and max_page > 1:
            return ConnectorResult(
                "ok",
                "paid orders span more than one page; count not stored",
                [],
            )
        customers = {
            str(item.get("customer_id"))
            for item in items
            if isinstance(item, dict) and item.get("customer_id")
        }
        count = Decimal(len(customers) if customers else len(items))
        source = "https://api.polar.sh/v1/orders/?status=paid"
        return ConnectorResult(
            "ok",
            f"{count} paying customers",
            [
                FactDraft(
                    "paying_customers",
                    count,
                    "count",
                    source,
                    "polar_orders",
                    Decimal("1"),
                    now,
                )
            ],
        )
