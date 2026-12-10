"""Research workers cannot spend."""

from uuid import uuid4

import pytest

from aipos.agents.fake_llm import FakeChatModel
from aipos.agents.registry import AGENTS
from aipos.errors import DomainError
from aipos.gateway.policy import AgentIdentity, PolicyGateway
from aipos.gateway.tools import build_default_registry


def test_research_allowlist_has_no_spend_or_send() -> None:
    tools = AGENTS["research"].tools
    assert "spend_cash" not in tools
    assert "send_external_message" not in tools
    assert "ledger.read" in tools
    gateway = PolicyGateway(build_default_registry(), env="dev", fake_model=FakeChatModel())
    identity = AgentIdentity(
        agent_name="research",
        run_id=uuid4(),
        venture_id=uuid4(),
        operator_id=uuid4(),
    )
    with pytest.raises(DomainError) as caught:
        gateway._identity_and_allowlist(identity, "spend_cash")
    assert caught.value.code == "NOT_ALLOW_LISTED"
