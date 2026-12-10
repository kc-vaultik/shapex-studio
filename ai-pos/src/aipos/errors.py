"""Domain errors mapped to structured HTTP bodies."""

from typing import Any


class DomainError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}
        super().__init__(message)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}


class BudgetExceeded(DomainError):
    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__("BUDGET_EXCEEDED", message, status=409, details=details)


class LiveTradeDenied(DomainError):
    def __init__(self, tool_name: str) -> None:
        super().__init__(
            "LIVE_TRADE_DENIED",
            f"{tool_name} is not registerable in v1; live trades and production payment rails are deny-listed",
            status=403,
            details={"tool": tool_name},
        )
