"""v1 model routing always uses the smallest allow-listed model."""

import pytest

from aipos.agents.registry import MODEL_ALLOWLIST, MODEL_RANK, select_model


def test_allowlist_is_ordered_smallest_first_and_index_zero_is_selected() -> None:
    ranks = [MODEL_RANK[name] for name in MODEL_ALLOWLIST]
    assert ranks == sorted(ranks)
    assert select_model(MODEL_ALLOWLIST) == MODEL_ALLOWLIST[0]
    assert MODEL_ALLOWLIST[0] == "fake-small"


def test_unordered_allowlist_is_rejected() -> None:
    with pytest.raises(ValueError):
        select_model(["fake-large", "fake-small"])
