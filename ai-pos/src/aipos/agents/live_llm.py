"""Anthropic and OpenAI chat calls. Used only when AIPOS_FAKE_LLM=0."""

from typing import Any

import httpx

from aipos.agents.fake_llm import Completion, Usage


class LiveChatModel:
    def __init__(self, provider: str, api_key: str, model: str) -> None:
        if provider not in {"anthropic", "openai"}:
            raise ValueError("provider must be anthropic or openai")
        if not api_key:
            raise RuntimeError(f"{provider} API key is empty")
        self.provider = provider
        self.api_key = api_key
        self.model = model

    async def acomplete(self, *, agent: str, messages: list[dict[str, Any]]) -> Completion:
        async with httpx.AsyncClient(timeout=60) as client:
            if self.provider == "anthropic":
                system, chat = _split_system(messages)
                response = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "max_tokens": 1024,
                        "system": system,
                        "messages": chat or [{"role": "user", "content": "Continue."}],
                    },
                )
                response.raise_for_status()
                body = response.json()
                text = "".join(block.get("text", "") for block in body.get("content") or [])
                usage = body.get("usage") or {}
                prompt = int(usage.get("input_tokens") or 0)
                completion = int(usage.get("output_tokens") or 0)
            else:
                response = await client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "content-type": "application/json",
                    },
                    json={"model": self.model, "messages": messages, "max_tokens": 1024},
                )
                response.raise_for_status()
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
