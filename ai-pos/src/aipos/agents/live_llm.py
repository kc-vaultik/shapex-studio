"""Live chat calls. The free path is an OpenAI-compatible Gemini endpoint.

Calls are queued one at a time. HTTP 429 and 503 wait on Retry-After, then
back off, and only then fail so a free-tier quota burst does not drop the call.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from aipos.agents.fake_llm import Completion, Usage
from aipos.errors import DomainError

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
GEMINI_MODEL = "gemini-3.8-flash"
GROQ_BASE = "https://api.groq.com/openai/v1"
_ATTEMPTS = 5
_queue: asyncio.Lock | None = None

Sleeper = Callable[[float], Awaitable[None]]


def _lock() -> asyncio.Lock:
    global _queue
    if _queue is None:
        _queue = asyncio.Lock()
    return _queue


class LiveChatModel:
    def __init__(
        self,
        provider: str,
        api_key: str,
        model: str,
        *,
        base_url: str = "",
        client: httpx.AsyncClient | None = None,
        sleeper: Sleeper | None = None,
    ) -> None:
        if provider not in {"anthropic", "openai", "gemini", "groq", "openai_compatible"}:
            raise ValueError("provider is not supported")
        if not api_key:
            raise RuntimeError(f"{provider} API key is empty")
        if provider == "openai_compatible" and not base_url:
            raise RuntimeError("openai_compatible needs a base URL")
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self._client = client
        self._sleeper = sleeper or asyncio.sleep

    async def acomplete(self, *, agent: str, messages: list[dict[str, Any]]) -> Completion:
        async with _lock():
            return await self._complete(agent=agent, messages=messages)

    async def _complete(self, *, agent: str, messages: list[dict[str, Any]]) -> Completion:
        if self.provider == "anthropic":
            system, chat = _split_system(messages)
            response = await self._post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                payload={
                    "model": self.model,
                    "max_tokens": 1024,
                    "system": system,
                    "messages": chat or [{"role": "user", "content": "Continue."}],
                },
            )
            body = response.json()
            text = "".join(block.get("text", "") for block in body.get("content") or [])
            usage = body.get("usage") or {}
            prompt = int(usage.get("input_tokens") or 0)
            completion = int(usage.get("output_tokens") or 0)
        else:
            response = await self._post(
                _chat_url(self.provider, self.base_url),
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "content-type": "application/json",
                },
                payload={"model": self.model, "messages": messages, "max_tokens": 1024},
            )
            body = response.json()
            text = body["choices"][0]["message"]["content"]
            usage = body.get("usage") or {}
            prompt = int(usage.get("prompt_tokens") or 0)
            completion = int(usage.get("completion_tokens") or 0)
        return Completion(
            content={"text": text, "agent": agent},
            usage=Usage(prompt, completion),
            model=self.model,
        )

    async def _post(
        self, url: str, *, headers: dict[str, str], payload: dict[str, Any]
    ) -> httpx.Response:
        own = self._client is None
        client = self._client or httpx.AsyncClient(timeout=60)
        delay = 1.0
        try:
            for attempt in range(_ATTEMPTS):
                response = await client.post(url, headers=headers, json=payload)
                if response.status_code not in {429, 503}:
                    response.raise_for_status()
                    return response
                if attempt == _ATTEMPTS - 1:
                    break
                retry_after = response.headers.get("retry-after", "")
                wait = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else delay
                await self._sleeper(min(wait, 30))
                delay = min(delay * 2, 30)
        finally:
            if own:
                await client.aclose()
        raise DomainError(
            "RATE_LIMITED",
            "the model stayed rate limited after backoff",
            status=429,
            details={"provider": self.provider, "model": self.model},
        )


def _chat_url(provider: str, base_url: str) -> str:
    if provider == "gemini":
        base = base_url or GEMINI_BASE
    elif provider == "groq":
        base = base_url or GROQ_BASE
    else:
        base = base_url or "https://api.openai.com/v1"
    return base.rstrip("/") + "/chat/completions"


def _split_system(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, str]]]:
    system: list[str] = []
    chat: list[dict[str, str]] = []
    for message in messages:
        role = str(message.get("role") or "user")
        content = message.get("content")
        text = content if isinstance(content, str) else str(content)
        if role == "system":
            system.append(text)
        else:
            chat.append({"role": role, "content": text})
    return "\n".join(system), chat
