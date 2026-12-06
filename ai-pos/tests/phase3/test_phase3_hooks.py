"""Days 61–90 hooks. These are interfaces, not finished behavior."""

import pytest

from aipos.control_plane.whatif import ForkNotImplemented
from aipos.integrations.shapex import idea_to_intake
from aipos.integrations.temporal import TemporalNotImplemented


def test_shapex_adapter_does_not_coerce_missing_scores() -> None:
    from aipos.errors import DomainError

    with pytest.raises(DomainError):
        idea_to_intake({"title": "Widget", "feasibility": 8})
    intake = idea_to_intake(
        {
            "title": "Widget",
            "description": "A focused tool.",
            "feasibility": 8,
            "market_demand": 8,
            "monetization": 7,
            "competition": 6,
            "risk": 7,
        }
    )
    assert intake["source"] == "shapex"
    assert intake["bucket"] in {"core", "cashflow", "option", "experiment"}


@pytest.mark.phase3
def test_temporal_and_whatif_are_hooks() -> None:
    import asyncio

    with pytest.raises(NotImplementedError):
        asyncio.run(TemporalNotImplemented().start_approval({}))
    with pytest.raises(NotImplementedError):
        asyncio.run(ForkNotImplemented().fork("venture:1", fork_label="what-if"))
