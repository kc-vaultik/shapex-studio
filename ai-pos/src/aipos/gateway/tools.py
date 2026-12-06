"""In-process tools. Nothing here opens a network connection or a brokerage."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from aipos.errors import LiveTradeDenied
from contracts.enums import LIVE_TRADE_ACTION_CLASSES, LIVE_TRADE_TOOLS

ToolFn = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class ToolSpec:
    name: str
    action_class: str
    fn: ToolFn


@dataclass
class ToolRegistry:
    tools: dict[str, ToolSpec] = field(default_factory=dict)
    calls: list[dict[str, Any]] = field(default_factory=list)

    def register(self, name: str, action_class: str, fn: ToolFn) -> None:
        if name in LIVE_TRADE_TOOLS or action_class in LIVE_TRADE_ACTION_CLASSES:
            raise LiveTradeDenied(name)
        if name in self.tools:
            raise ValueError(f"tool {name} is already registered")
        self.tools[name] = ToolSpec(name=name, action_class=action_class, fn=fn)

    def get(self, name: str) -> ToolSpec:
        try:
            return self.tools[name]
        except KeyError as exc:
            raise KeyError(name) from exc


async def _record(args: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "echo": args}


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("ledger.read", "read", _record)
    registry.register("claims.read", "read", _record)
    registry.register("artifact.write", "draft", _record)
    registry.register("llm.complete", "model", _record)
    registry.register("metered_work", "metered", _record)
    registry.register("send_external_message", "send_external_message", _record)
    registry.register("spend_cash", "spend_cash", _record)
    registry.register("scale_venture", "scale_venture", _record)
    registry.register("kill_venture", "kill_venture", _record)
    registry.register("raise_budget", "raise_budget", _record)
    registry.register("record_directive", "draft", _record)
    registry.register("set_priority", "draft", _record)
    registry.register("set_goal", "draft", _record)
    registry.register("set_unit_status", "draft", _record)
    return registry
