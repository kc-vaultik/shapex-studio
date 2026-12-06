"""Process-wide wiring: database, checkpointer, gateway, compiled graph."""

from dataclasses import dataclass
from typing import Any

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from aipos.agents.fake_llm import build_chat_model
from aipos.config import Settings, load_settings
from aipos.db import make_engine, make_session_factory
from aipos.gateway.policy import PolicyGateway
from aipos.gateway.tools import build_default_registry
from aipos.ledger.seed import seed
from aipos.observability.tracing import configure_tracing


@dataclass
class AppRuntime:
    settings: Settings
    engine: Any
    session_factory: Any
    fake_model: Any
    registry: Any
    gateway: PolicyGateway
    checkpointer: Any
    checkpointer_cm: Any
    graph: Any

    @classmethod
    async def open(cls, settings: Settings | None = None) -> "AppRuntime":
        cfg = settings or load_settings()
        configure_tracing(cfg.trace_file, cfg.otlp_endpoint)
        engine = make_engine(cfg.database_url)
        factory = make_session_factory(engine)
        fake = build_chat_model(fake_llm=cfg.fake_llm)
        registry = build_default_registry()
        gateway = PolicyGateway(registry, env=cfg.env, fake_model=fake)
        cm = AsyncPostgresSaver.from_conn_string(cfg.checkpoint_url)
        checkpointer = await cm.__aenter__()
        await checkpointer.setup()
        from aipos.control_plane.graph import build_graph

        graph = build_graph().compile(checkpointer=checkpointer)
        runtime = cls(
            settings=cfg,
            engine=engine,
            session_factory=factory,
            fake_model=fake,
            registry=registry,
            gateway=gateway,
            checkpointer=checkpointer,
            checkpointer_cm=cm,
            graph=graph,
        )
        async with factory() as session:
            async with session.begin():
                await seed(session, cfg)
        if cfg.seed_demo:
            from aipos.ledger.demo import seed_demo

            await seed_demo(runtime)
        return runtime

    async def restart_checkpointer(self) -> None:
        """Simulate a worker crash: new connection, same Postgres checkpoints."""
        await self.checkpointer_cm.__aexit__(None, None, None)
        self.checkpointer_cm = AsyncPostgresSaver.from_conn_string(self.settings.checkpoint_url)
        self.checkpointer = await self.checkpointer_cm.__aenter__()
        from aipos.control_plane.graph import build_graph

        self.graph = build_graph().compile(checkpointer=self.checkpointer)

    async def aclose(self) -> None:
        await self.checkpointer_cm.__aexit__(None, None, None)
        await self.engine.dispose()
