"""Thin ShapeX idea-source adapter.

This module does not import shapex-studio. It accepts a plain mapping with the
public score fields ShapeX already produces (feasibility, market demand,
monetization, competition, risk) and turns that into venture intake. Missing
scores raise; they are not filled with zeros.
"""

from collections.abc import Mapping
from decimal import Decimal

from aipos.errors import DomainError

_SCORE_FIELDS = ("feasibility", "market_demand", "monetization", "competition", "risk")


def idea_to_intake(idea: Mapping[str, object]) -> dict[str, object]:
    title = idea.get("title")
    if not isinstance(title, str) or not title.strip():
        raise DomainError("SHAPEX_IDEA_INVALID", "title is required", status=422)
    scores: dict[str, Decimal] = {}
    for field in _SCORE_FIELDS:
        raw = idea.get(field)
        if raw is None or raw == "":
            raise DomainError(
                "SHAPEX_IDEA_INVALID",
                f"{field} is required and is not coerced to zero",
                status=422,
                details={"field": field},
            )
        score = Decimal(str(raw))
        if score < Decimal("1") or score > Decimal("10"):
            raise DomainError(
                "SHAPEX_IDEA_INVALID", f"{field} must be between 1 and 10", status=422
            )
        scores[field] = score
    # Low-risk, high-demand ideas land in cashflow; incomplete bets stay experiments.
    bucket = "experiment"
    if scores["market_demand"] >= Decimal("7") and scores["risk"] >= Decimal("7"):
        bucket = "cashflow"
    elif scores["feasibility"] >= Decimal("8") and scores["monetization"] >= Decimal("7"):
        bucket = "core"
    return {
        "name": title.strip(),
        "venture_type": "saas",
        "bucket": bucket,
        "thesis": str(idea.get("description") or title).strip(),
        "scores": {key: str(value) for key, value in scores.items()},
        "source": "shapex",
    }
