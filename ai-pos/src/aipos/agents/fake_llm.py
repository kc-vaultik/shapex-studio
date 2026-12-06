"""Deterministic chat model. Records calls and returns scripted structured output.

No network. Real providers stay behind AIPOS_FAKE_LLM=0 and are not the default.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True, slots=True)
class Completion:
    content: dict[str, Any]
    usage: Usage
    model: str


@dataclass
class FakeChatModel:
    model: str = "fake-small"
    calls: list[dict[str, Any]] = field(default_factory=list)

    def peek_usage(self, agent: str) -> Usage:
        script = _SCRIPTS[agent]
        return Usage(input_tokens=script["input_tokens"], output_tokens=script["output_tokens"])

    def complete(self, *, agent: str, messages: list[dict[str, Any]]) -> Completion:
        script = _SCRIPTS[agent]
        self.calls.append({"agent": agent, "model": self.model, "messages": messages})
        content = dict(script["content"])
        return Completion(
            content=content,
            usage=Usage(input_tokens=script["input_tokens"], output_tokens=script["output_tokens"]),
            model=self.model,
        )


_SCRIPTS: dict[str, dict[str, Any]] = {
    "builder": {
        "input_tokens": 120,
        "output_tokens": 80,
        "content": {
            "artifact": "local draft",
            "assumptions": ["public criteria only", "no external side effects"],
        },
    },
    "verifier": {
        "input_tokens": 90,
        "output_tokens": 40,
        "content": {"refuted": False, "notes": "refute this review found no unsupported numbers"},
    },
    "research": {
        "input_tokens": 30,
        "output_tokens": 20,
        "content": {"claims": []},
    },
}


class LiveProviderDisabled(RuntimeError):
    pass


def build_chat_model(*, fake_llm: bool) -> FakeChatModel:
    if not fake_llm:
        raise LiveProviderDisabled(
            "AIPOS_FAKE_LLM is off. This build does not call a live provider; set AIPOS_FAKE_LLM=1."
        )
    return FakeChatModel()
