"""Environment configuration. Secrets come from the environment, never from the repo."""

import os
from dataclasses import dataclass


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str
    checkpoint_url: str
    api_key: str
    env: str
    fake_llm: bool
    otlp_endpoint: str | None
    trace_file: str
    run_inline: bool
    approval_timeout_s: int
    operator_name: str
    seed_demo: bool
    phoenix_ui: str

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"


def load_settings() -> Settings:
    database_url = os.environ["DATABASE_URL"]
    checkpoint = os.getenv("AIPOS_CHECKPOINT_URL")
    if not checkpoint:
        checkpoint = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    api_key = os.environ.get("AIPOS_API_KEY", "")
    if not api_key:
        raise RuntimeError("AIPOS_API_KEY is required")
    env = os.getenv("AIPOS_ENV", "dev")
    if env not in {"dev", "paper", "prod"}:
        raise RuntimeError("AIPOS_ENV must be dev, paper, or prod")
    otlp = os.getenv("AIPOS_OTLP_ENDPOINT") or None
    return Settings(
        database_url=database_url,
        checkpoint_url=checkpoint,
        api_key=api_key,
        env=env,
        fake_llm=_flag("AIPOS_FAKE_LLM", "1"),
        otlp_endpoint=otlp,
        trace_file=os.getenv("AIPOS_TRACE_FILE", "var/traces.jsonl"),
        run_inline=_flag("AIPOS_RUN_INLINE", "1"),
        approval_timeout_s=int(os.getenv("AIPOS_APPROVAL_TIMEOUT_S", "86400")),
        operator_name=os.getenv("AIPOS_OPERATOR_NAME", "operator"),
        seed_demo=_flag("AIPOS_SEED_DEMO", "0"),
        phoenix_ui=os.getenv("AIPOS_PHOENIX_UI", "http://127.0.0.1:6006"),
    )
