"""Days 31–60 hooks. The golden runner is not populated for every venture type."""

from pathlib import Path

import pytest

from aipos.control_plane.debate import DebateNotImplemented
from aipos.evals.passk import pass_at_k


def test_pass_at_k_math() -> None:
    assert pass_at_k(successes=4, trials=4, k=1) == 1
    assert pass_at_k(successes=2, trials=4, k=3) == 0
    assert pass_at_k(successes=3, trials=4, k=2) == 0.5


@pytest.mark.phase2
@pytest.mark.skip(
    reason="Days 31-60: golden set is not populated for every venture type; pass^k CI gate is a hook"
)
def test_golden_passk_regression_gate() -> None:
    golden = Path(__file__).resolve().parents[2] / "fixtures" / "golden"
    assert golden.is_dir()


@pytest.mark.phase2
def test_debate_port_is_not_implemented() -> None:
    debate = DebateNotImplemented()
    with pytest.raises(NotImplementedError):
        import asyncio

        asyncio.run(debate.scale_case([]))
