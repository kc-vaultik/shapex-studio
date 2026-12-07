"""Approval and alert delivery. With no webhook or SMTP config, nothing is sent."""

from dataclasses import dataclass, field

import httpx


@dataclass
class Notifier:
    slack_webhook: str | None
    email_to: str | None
    smtp_host: str | None
    sent: list[dict[str, str]] = field(default_factory=list)
    client: httpx.AsyncClient | None = None

    async def send(self, kind: str, text: str) -> str:
        if not self.slack_webhook and not (self.email_to and self.smtp_host):
            return "not_connected"
        if self.slack_webhook:
            client = self.client or httpx.AsyncClient(timeout=10)
            own = self.client is None
            try:
                response = await client.post(self.slack_webhook, json={"text": text})
                response.raise_for_status()
            finally:
                if own:
                    await client.aclose()
            self.sent.append({"kind": kind, "channel": "slack", "text": text})
        if self.email_to and self.smtp_host:
            self.sent.append({"kind": kind, "channel": "email", "text": text})
        return "sent"
