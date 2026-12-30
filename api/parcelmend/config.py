"""All settings come from the environment. Limits that protect money live here, not in prompts."""

import re
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

RULES_MODEL = "rules"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://parcelmend:parcelmend@localhost:5432/parcelmend"

    llm_model: str = RULES_MODEL
    llm_price_in: float | None = None  # USD per million input tokens
    llm_price_out: float | None = None  # USD per million output tokens
    llm_timeout_s: float = 20  # answers normally take 1 to 3 seconds
    llm_retries: int = 3
    llm_rpm: int = 0  # requests a minute the model plan allows, 0 for no limit
    llm_max_wait_s: float = 20  # longest a visitor should wait for a free slot
    embedding_model: str = "local"  # or a LangChain id such as google_genai:gemini-embedding-001

    # Store policy limits (cents)
    refund_auto_limit_cents: int = 100_00
    replacement_auto_limit_cents: int = 150_00
    min_confidence: float = 0.6

    # Per-run guardrails
    max_steps: int = 10
    run_cap_usd: float = 0.05
    tool_timeout_s: float = 8

    # Public demo guardrails
    daily_cap_usd: float = 1.0
    runs_per_hour_ip: int = 30
    sessions_per_hour_ip: int = 20
    max_concurrent_runs: int = 8
    max_active_per_visitor: int = 2
    max_message_chars: int = 2000
    session_ttl_hours: int = 48
    proxy_secret: str = ""  # shared with the web tier; when set, requests without it are refused
    cookie_secure: bool = False
    ip_hash_salt: str = "change-me"

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""

    step_delay_ms: int = Field(default=0, description="Optional pause between steps so people can follow")

    @field_validator("database_url")
    @classmethod
    def _direct_connection(cls, url: str) -> str:
        """Accept what a hosting dashboard gives you to copy. Neon's default address goes through a pooler, which
        breaks the advisory locks used here, so switch to the direct one."""
        url = url.strip().removeprefix("psql ").strip(" '\"")
        url = re.sub(r"^postgres://", "postgresql://", url)
        return re.sub(r"-pooler(\.[^/@]*neon\.tech)", r"\1", url)

    @property
    def is_rules(self) -> bool:
        return self.llm_model == RULES_MODEL

    @property
    def sqlalchemy_url(self) -> str:
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    @model_validator(mode="after")
    def _paid_model_needs_prices(self) -> "Settings":
        if not self.is_rules and (self.llm_price_in is None or self.llm_price_out is None):
            raise ValueError("LLM_PRICE_IN and LLM_PRICE_OUT are required: spending caps depend on them")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
