"""Environment configuration. Secrets come from the environment, never from the repo."""

import os
from dataclasses import dataclass
from decimal import Decimal

_WEAK_KEYS = frozenset({"test-key", "dev-local-key", "change-me", "password", "secret", "aipos"})


def _flag(name: str, default: str) -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _optional(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None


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
    registry_file: str | None
    github_token: str
    github_app_id: str
    github_app_private_key: str
    stripe_secret_key: str
    polar_access_token: str
    cloudflare_api_token: str
    google_client_id: str
    google_client_secret: str
    google_refresh_token: str
    slack_webhook: str | None
    alert_email: str | None
    smtp_host: str | None
    anthropic_api_key: str
    openai_api_key: str
    llm_provider: str
    llm_model: str
    global_cost_cap_usd: Decimal | None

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
    fake_llm = _flag("AIPOS_FAKE_LLM", "1")
    anthropic = os.getenv("AIPOS_ANTHROPIC_API_KEY", "").strip()
    openai = os.getenv("AIPOS_OPENAI_API_KEY", "").strip()
    if env == "prod":
        if fake_llm:
            raise RuntimeError("AIPOS_FAKE_LLM must be 0 when AIPOS_ENV=prod")
        if api_key.lower() in _WEAK_KEYS or len(api_key) < 24:
            raise RuntimeError("AIPOS_API_KEY is too weak for prod")
        if not anthropic and not openai:
            raise RuntimeError("prod needs AIPOS_ANTHROPIC_API_KEY or AIPOS_OPENAI_API_KEY")
    cap = os.getenv("AIPOS_GLOBAL_COST_CAP_USD", "").strip()
    otlp = os.getenv("AIPOS_OTLP_ENDPOINT") or None
    provider = os.getenv("AIPOS_LLM_PROVIDER", "anthropic").strip() or "anthropic"
    return Settings(
        database_url=database_url,
        checkpoint_url=checkpoint,
        api_key=api_key,
        env=env,
        fake_llm=fake_llm,
        otlp_endpoint=otlp,
        trace_file=os.getenv("AIPOS_TRACE_FILE", "var/traces.jsonl"),
        run_inline=_flag("AIPOS_RUN_INLINE", "1"),
        approval_timeout_s=int(os.getenv("AIPOS_APPROVAL_TIMEOUT_S", "86400")),
        operator_name=os.getenv("AIPOS_OPERATOR_NAME", "operator"),
        seed_demo=_flag("AIPOS_SEED_DEMO", "0"),
        phoenix_ui=os.getenv("AIPOS_PHOENIX_UI", "http://127.0.0.1:6006"),
        registry_file=_optional("AIPOS_REGISTRY_FILE"),
        github_token=os.getenv("AIPOS_GITHUB_TOKEN", "").strip(),
        github_app_id=os.getenv("AIPOS_GITHUB_APP_ID", "").strip(),
        github_app_private_key=os.getenv("AIPOS_GITHUB_APP_PRIVATE_KEY", "").strip(),
        stripe_secret_key=os.getenv("AIPOS_STRIPE_SECRET_KEY", "").strip(),
        polar_access_token=os.getenv("AIPOS_POLAR_ACCESS_TOKEN", "").strip(),
        cloudflare_api_token=os.getenv("AIPOS_CLOUDFLARE_API_TOKEN", "").strip(),
        google_client_id=os.getenv("AIPOS_GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("AIPOS_GOOGLE_CLIENT_SECRET", "").strip(),
        google_refresh_token=os.getenv("AIPOS_GOOGLE_REFRESH_TOKEN", "").strip(),
        slack_webhook=_optional("AIPOS_SLACK_WEBHOOK"),
        alert_email=_optional("AIPOS_ALERT_EMAIL"),
        smtp_host=_optional("AIPOS_SMTP_HOST"),
        anthropic_api_key=anthropic,
        openai_api_key=openai,
        llm_provider=provider,
        llm_model=os.getenv("AIPOS_LLM_MODEL", "").strip(),
        global_cost_cap_usd=Decimal(cap) if cap else None,
    )
