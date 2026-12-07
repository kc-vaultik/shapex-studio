"""Cloudflare Workers analytics. No token or account id means no facts."""

from aipos.connectors.base import ConnectorResult


class CloudflareConnector:
    name = "cloudflare"

    def applies(self, spec: dict[str, object]) -> bool:
        return bool(spec.get("enabled"))

    async def collect(self, settings: object, spec: dict[str, object]) -> ConnectorResult:
        if not self.applies(spec):
            return ConnectorResult(
                "not_connected", "Cloudflare is not configured for this unit", []
            )
        token = str(getattr(settings, "cloudflare_api_token", "") or "")
        account = spec.get("account_id")
        if not token:
            return ConnectorResult("not_connected", "Cloudflare API token is missing", [])
        if not isinstance(account, str) or not account.strip():
            return ConnectorResult("not_connected", "Cloudflare account id is not set", [])
        return ConnectorResult(
            "not_connected",
            "Cloudflare Workers analytics are not queried by this build",
            [],
        )
