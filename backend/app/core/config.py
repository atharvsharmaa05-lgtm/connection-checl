"""Application settings (Pydantic Settings).

Everything is env-overridable with the ``CC_`` prefix. Defaults are chosen so the backend
boots and every feature works with zero configuration (SQLite + scripted LLM fallback),
matching the demo's graceful-degradation philosophy.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CC_", env_file=".env", extra="ignore", populate_by_name=True
    )

    # --- General ---
    environment: Literal["dev", "staging", "production"] = "dev"
    debug: bool = True
    app_name: str = "Closer"

    # --- Data layer ---
    # SQLite by default for local dev; use a postgresql+psycopg:// DSN in production.
    database_url: str = "sqlite:///./connection_check.db"

    # --- LLM gateway ---
    # "scripted"           — no network; always returns a safe, valid ModelTurn (zero-config).
    # "groq"               — Groq Cloud via the official SDK (recommended for the MVP).
    # "openai_compatible"  — any OpenAI-style chat-completions endpoint (vLLM, OpenAI, etc.).
    llm_provider: Literal["scripted", "groq", "openai_compatible"] = "scripted"
    llm_model: str = ""
    llm_timeout_seconds: float = 30.0
    # If the external provider fails, fall back to the scripted provider rather than erroring.
    llm_fallback_to_scripted: bool = True

    # --- Groq provider (llm_provider="groq") ---
    # The key is read from CC_GROQ_API_KEY or the bare GROQ_API_KEY; it lives server-side ONLY
    # and is never sent to the browser. Get a free key at https://console.groq.com.
    groq_api_key: str = Field(
        default="", validation_alias=AliasChoices("CC_GROQ_API_KEY", "GROQ_API_KEY")
    )
    groq_model: str = Field(
        default="llama-3.3-70b-versatile",
        validation_alias=AliasChoices("CC_GROQ_MODEL", "GROQ_MODEL"),
    )

    # --- openai_compatible provider (llm_provider="openai_compatible") ---
    llm_base_url: str = ""
    llm_api_key: str = ""

    # --- Safety policy ---
    # When true, a missing/unknown age band is treated as a minor (stricter policy pack).
    treat_unknown_age_as_minor: bool = True
    # Per-session soft budgets — dependency prevention (ARCHITECTURE.md §6).
    session_message_budget: int = 40
    session_minutes_budget: int = 45
    # Default country used for crisis-resource lookup when the client provides none.
    default_country: str = "INT"  # INT = international directories

    # --- Retention (days) ---
    conversation_retention_days: int = 90
    safety_log_retention_days: int = 365

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


@lru_cache
def get_settings() -> Settings:
    return Settings()
