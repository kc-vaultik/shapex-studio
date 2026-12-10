"""Read-only Stripe metrics. A missing restricted key writes nothing."""

from datetime import UTC, datetime
from decimal import Decimal

import httpx

from aipos.connectors.base import ConnectorResult, FactDraft


class StripeConnector:
    name = "stripe"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        if spec.get("enabled") is False:
            return False
        return bool(getattr(settings, "stripe_secret_key", "") or "")

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "Stripe read-only key is missing", [])
        key = str(settings.stripe_secret_key)
        own = self._client is None
        client = self._client or httpx.AsyncClient(timeout=20)
        now = datetime.now(UTC)
        try:
            response = await client.get(
                "https://api.stripe.com/v1/subscriptions",
                params={"status": "active", "limit": "100"},
                auth=(key, ""),
            )
            response.raise_for_status()
            payload = response.json()
        finally:
            if own:
                await client.aclose()
        subs = payload.get("data") or []
        mrr = Decimal("0")
        for sub in subs:
            for item in (sub.get("items") or {}).get("data") or []:
                price = item.get("price") or {}
                amount = Decimal(str(price.get("unit_amount") or 0)) / Decimal("100")
                interval = (price.get("recurring") or {}).get("interval")
                qty = Decimal(str(item.get("quantity") or 1))
                if interval == "year":
                    amount = amount / Decimal("12")
                elif interval not in {None, "month"}:
                    continue
                mrr += amount * qty
        source = "https://api.stripe.com/v1/subscriptions?status=active"
        confidence = Decimal("0.7") if payload.get("has_more") else Decimal("1")
        facts = [
            FactDraft("mrr_usd", mrr, "usd", source, "stripe_subscriptions", confidence, now),
            FactDraft(
                "paying_subscriptions",
                Decimal(len(subs)),
                "count",
                source,
                "stripe_subscriptions",
                confidence,
                now,
            ),
        ]
        return ConnectorResult("ok", f"{len(subs)} active subscriptions", facts)
