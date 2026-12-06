"""Domain enums. Stages and statuses are distinct on purpose."""

from enum import StrEnum


class VentureStage(StrEnum):
    idea = "idea"
    validate = "validate"
    build = "build"
    scale = "scale"
    kill = "kill"
    spinout = "spinout"
    archived = "archived"


class VentureStatus(StrEnum):
    active = "active"
    hold = "hold"
    blocked = "blocked"
    terminal = "terminal"


class VentureType(StrEnum):
    consulting = "consulting"
    saas = "saas"
    education = "education"
    marketplace = "marketplace"
    property = "property"
    trading_experiment = "trading_experiment"
    research = "research"
    internal_tool = "internal_tool"
    other = "other"


class WorkItemStatus(StrEnum):
    queued = "queued"
    reserved = "reserved"
    running = "running"
    awaiting_approval = "awaiting_approval"
    completing = "completing"
    done = "done"
    failed = "failed"
    rolled_back = "rolled_back"


class Recommendation(StrEnum):
    kill = "kill"
    hold = "hold"
    continue_ = "continue"
    double_down = "double_down"
    spinout = "spinout"


class OwnerRole(StrEnum):
    """Measurement owners. The builder is intentionally absent."""

    verifier = "verifier"
    data_layer = "data_layer"
    operator = "operator"


class KillCriterionStatus(StrEnum):
    active = "active"
    waived = "waived"


class ReservationKind(StrEnum):
    usd = "usd"
    cash_cents = "cash_cents"
    operator_hours = "operator_hours"
    tokens = "tokens"


class BudgetReservationStatus(StrEnum):
    reserved = "reserved"
    committed = "committed"
    released = "released"


class EnvironmentName(StrEnum):
    dev = "dev"
    paper = "paper"
    prod = "prod"


class ApprovalStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    edited = "edited"
    hold = "hold"


# Cooper-style allocation overlay. Not a venture stage.
STRATEGIC_BUCKETS: tuple[str, ...] = ("core", "cashflow", "option", "experiment")

# Legal stage edges. `hold` is a status, not a stage. See ARCHITECTURE.md §5.
LEGAL_STAGE_TRANSITIONS: dict[str, frozenset[str]] = {
    VentureStage.idea.value: frozenset({VentureStage.validate.value, VentureStage.kill.value}),
    VentureStage.validate.value: frozenset(
        {VentureStage.build.value, VentureStage.idea.value, VentureStage.kill.value}
    ),
    VentureStage.build.value: frozenset(
        {VentureStage.scale.value, VentureStage.validate.value, VentureStage.kill.value}
    ),
    VentureStage.scale.value: frozenset({VentureStage.spinout.value, VentureStage.kill.value}),
    VentureStage.kill.value: frozenset({VentureStage.archived.value}),
    VentureStage.spinout.value: frozenset({VentureStage.archived.value}),
    VentureStage.archived.value: frozenset(),
}

TERMINAL_STAGES: frozenset[str] = frozenset(
    {VentureStage.kill.value, VentureStage.spinout.value, VentureStage.archived.value}
)

# Always gated in v1. Live trades are not in this set: they are not registerable at all.
GATED_ACTION_CLASSES: frozenset[str] = frozenset(
    {
        "spend_cash",
        "send_external_message",
        "scale_venture",
        "kill_venture",
        "raise_budget",
        "publish",
        "use_secret",
        "move_cash",
    }
)

# v1 deny-list. These names cannot be registered or allow-listed.
LIVE_TRADE_TOOLS: frozenset[str] = frozenset(
    {
        "live_trade",
        "place_order",
        "broker.place_order",
        "execute_live_trade",
        "submit_order",
        "broker.submit_order",
        "charge_card",
        "stripe.charge",
        "production_payment",
    }
)

LIVE_TRADE_ACTION_CLASSES: frozenset[str] = frozenset(
    {"live_trade", "place_order", "production_payment"}
)
