"""Configuration.

Secrets come from the environment only — never from a file in the repository,
never from a CLI argument (arguments leak through `ps` and shell history).
`pydantic-settings` reads `.env` for local development; in production the values
are injected by the platform.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from codesentry.llm.client import LlmConfig, Provider
from codesentry.models import Severity


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- LLM (entirely optional) ---
    #
    # Two ways to configure, and you only need one:
    #
    #   1. Per-provider keys plus an ordered chain (recommended). Set
    #      GEMINI_API_KEY and GROQ_API_KEY and leave LLM_PROVIDERS at its
    #      default, and the scanner uses Gemini first, falling back to Groq.
    #      Both have free tiers, and free tiers rate-limit, so a second provider
    #      is what keeps the LLM pass working rather than silently skipping.
    #
    #   2. A single provider via LLM_PROVIDER + LLM_API_KEY (the original form,
    #      still supported).
    llm_provider: Provider = "none"
    llm_api_key: str | None = Field(default=None, repr=False)
    llm_model: str | None = None
    llm_max_files: int = 12

    #: Ordered fallback chain, used when per-provider keys are set.
    llm_providers: str = "gemini,groq"

    gemini_api_key: str | None = Field(default=None, repr=False)
    groq_api_key: str | None = Field(default=None, repr=False)
    openai_api_key: str | None = Field(default=None, repr=False)
    anthropic_api_key: str | None = Field(default=None, repr=False)

    #: Per-provider model overrides, for when a provider retires a model id.
    gemini_model: str | None = None
    groq_model: str | None = None
    openai_model: str | None = None
    anthropic_model: str | None = None

    # --- Analysis ---
    min_severity: Severity = Severity.LOW
    enable_static_tools: bool = True
    enable_git_history: bool = True
    enable_llm: bool = True

    # --- Web service limits ---
    max_concurrent_scans: int = 2
    scan_timeout_seconds: int = 300
    rate_limit_per_hour: int = 20
    #: Findings are held in memory only, and evicted after this long.
    result_ttl_seconds: int = 3600

    # --- Supabase (optional; only the multi-user dashboard needs it) ---
    #: e.g. https://abcdefgh.supabase.co
    supabase_url: str | None = None
    #: Publishable/anon key. Safe to expose to the browser; always under RLS.
    supabase_anon_key: str | None = Field(default=None, repr=False)
    #: Bypasses RLS entirely. Server-side only — never send this to a client.
    supabase_service_role_key: str | None = Field(default=None, repr=False)
    #: Legacy HS256 projects only. Asymmetric projects use JWKS and need nothing here.
    supabase_jwt_secret: str | None = Field(default=None, repr=False)

    #: Origins allowed to call the API from a browser. Never "*" when credentials
    #: are involved, so it is an explicit list.
    cors_origins: str = "http://127.0.0.1:8000,http://localhost:8000"

    #: When true, an unauthenticated dashboard is served (single-user local mode).
    #: Forced off as soon as Supabase is configured.
    allow_anonymous_dashboard: bool = True

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def auth_enabled(self) -> bool:
        """Auth is on precisely when Supabase is configured."""
        return bool(self.supabase_url and self.supabase_anon_key)

    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def _key_for(self, provider: str) -> str | None:
        return {
            "gemini": self.gemini_api_key,
            "groq": self.groq_api_key,
            "openai": self.openai_api_key,
            "anthropic": self.anthropic_api_key,
        }.get(provider)

    def _model_for(self, provider: str) -> str | None:
        return {
            "gemini": self.gemini_model,
            "groq": self.groq_model,
            "openai": self.openai_model,
            "anthropic": self.anthropic_model,
        }.get(provider)

    def llm_chain(self) -> list[LlmConfig]:
        """The ordered provider chain. Empty means the LLM pass is off.

        Per-provider keys take precedence over the single-provider form, and a
        provider with no key is dropped rather than attempted — trying it would
        just add a guaranteed failure and a confusing log line.
        """
        if not self.enable_llm:
            return []

        chain: list[LlmConfig] = []
        for raw in self.llm_providers.split(","):
            provider = raw.strip().lower()
            if provider in {"", "none"}:
                continue
            key = self._key_for(provider)
            if not key:
                continue
            chain.append(
                LlmConfig(
                    provider=provider,  # type: ignore[arg-type]
                    api_key=key,
                    model=self._model_for(provider),
                )
            )

        if chain:
            return chain

        # Fall back to the single-provider configuration.
        single = LlmConfig(
            provider=self.llm_provider,
            api_key=self.llm_api_key,
            model=self.llm_model,
        )
        return [single] if single.enabled else []

    def llm_config(self) -> LlmConfig:
        """The primary provider. Kept for callers that want just one."""
        chain = self.llm_chain()
        return chain[0] if chain else LlmConfig(provider="none")

    def llm_summary(self) -> list[dict[str, str]]:
        """What is configured, for `llm-check` and the dashboard. No keys."""
        return [
            {"provider": c.provider, "model": c.resolved_model()} for c in self.llm_chain()
        ]


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings  # noqa: PLW0603
    if _settings is None:
        _settings = Settings()
    return _settings
