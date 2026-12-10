"""Per-task runtime handle. Graph nodes read it; it imports nothing from the graph."""

from contextvars import ContextVar, Token
from typing import Any

_RUNTIME: ContextVar[Any] = ContextVar("aipos_runtime")


def set_runtime(runtime: Any) -> Token[Any]:
    return _RUNTIME.set(runtime)


def reset_runtime(token: Token[Any]) -> None:
    _RUNTIME.reset(token)


def get_runtime() -> Any:
    return _RUNTIME.get()
