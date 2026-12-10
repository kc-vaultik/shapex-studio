"""Deploy URL probe. Latency is measured on the request. No URL means not connected."""

import time
from datetime import UTC, datetime
from decimal import Decimal

import httpx

from aipos.connectors.base import ConnectorResult, FactDraft


class HttpProbeConnector:
    name = "http"

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def configured(self, settings: object, spec: dict[str, object]) -> bool:
        urls = spec.get("urls")
        return isinstance(urls, list) and any(
            isinstance(item, str) and item.startswith("http") for item in urls
        )

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.configured(settings, spec):
            return ConnectorResult("not_connected", "no deploy URLs configured", [])
        urls = [str(item) for item in spec.get("urls", []) if isinstance(item, str)]
        own = self._client is None
        client = self._client or httpx.AsyncClient(timeout=15, follow_redirects=True)
        facts: list[FactDraft] = []
        now = datetime.now(UTC)
        try:
            for url in urls:
                started = time.perf_counter()
                try:
                    response = await client.get(url)
                    up = Decimal("1") if response.status_code < 500 else Decimal("0")
                except httpx.HTTPError:
                    up = Decimal("0")
                elapsed_ms = Decimal(str(round((time.perf_counter() - started) * 1000, 3)))
                facts.append(FactDraft("up", up, "bool", url, "http_probe", Decimal("1"), now))
                facts.append(
                    FactDraft("latency_ms", elapsed_ms, "ms", url, "http_probe", Decimal("1"), now)
                )
        finally:
            if own:
                await client.aclose()
        return ConnectorResult("ok", f"{len(urls)} urls", facts)
