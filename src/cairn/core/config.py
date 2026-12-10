import os
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Maps BROKEJ_ (deprecated) → CAIRN_ (canonical)
_LEGACY_MAP = {
    "BROKEJ_DATABASE_URL": "CAIRN_DATABASE_URL",
    "BROKEJ_SOURCE_STORAGE": "CAIRN_SOURCE_STORAGE",
    "BROKEJ_LOG_LEVEL": "CAIRN_LOG_LEVEL",
    "BROKEJ_HTTP_TIMEOUT_SECONDS": "CAIRN_HTTP_TIMEOUT_SECONDS",
    "BROKEJ_DISCOVERY_USER_AGENT": "CAIRN_DISCOVERY_USER_AGENT",
    "BROKEJ_DISCOVERY_INTERVAL_MINUTES": "CAIRN_DISCOVERY_INTERVAL_MINUTES",
    "BROKEJ_SCHEDULER_TIMEZONE": "CAIRN_SCHEDULER_TIMEZONE",
}


class Settings(BaseSettings):
    # populate_by_name=True matters here: every field below sets validation_alias,
    # and without this, pydantic refuses to populate a field from its own keyword
    # name at all (only from the alias/env var) — so `Settings(source_storage=...)`
    # silently falls back to the field default instead of erroring or applying.
    # Discovered 2026-12-06: this caused `Settings(source_storage=tmp_path / "sources")`
    # in test/demo code to be silently ignored, writing real application manifests into
    # the repo's `data/sources/applications/` instead of the intended temp directory.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    database_url: str = Field(
        default="sqlite:///./data/brokej.db",
        validation_alias=AliasChoices("CAIRN_DATABASE_URL", "BROKEJ_DATABASE_URL"),
    )
    source_storage: Path = Field(
        default=Path("./data/sources"),
        validation_alias=AliasChoices("CAIRN_SOURCE_STORAGE", "BROKEJ_SOURCE_STORAGE"),
    )
    workspace_config_path: Path = Field(
        default=Path("./data/workspace.json"),
        validation_alias="CAIRN_WORKSPACE_CONFIG",
    )
    log_level: str = Field(
        default="INFO",
        validation_alias=AliasChoices("CAIRN_LOG_LEVEL", "BROKEJ_LOG_LEVEL"),
    )
    http_timeout_seconds: float = Field(
        default=20,
        gt=0,
        le=120,
        validation_alias=AliasChoices("CAIRN_HTTP_TIMEOUT_SECONDS", "BROKEJ_HTTP_TIMEOUT_SECONDS"),
    )
    discovery_user_agent: str = Field(
        default="Cairn/0.1 (+local-job-discovery)",
        validation_alias=AliasChoices("CAIRN_DISCOVERY_USER_AGENT", "BROKEJ_DISCOVERY_USER_AGENT"),
    )
    discovery_interval_minutes: int = Field(
        default=1440,
        ge=1,
        validation_alias=AliasChoices(
            "CAIRN_DISCOVERY_INTERVAL_MINUTES", "BROKEJ_DISCOVERY_INTERVAL_MINUTES"
        ),
    )
    scheduler_timezone: str = Field(
        default="UTC",
        validation_alias=AliasChoices("CAIRN_SCHEDULER_TIMEZONE", "BROKEJ_SCHEDULER_TIMEZONE"),
    )

    # P4 — optional, privacy-gated LLM router. Unset by default: No-LLM mode.
    llm_local_base_url: str | None = Field(
        default=None, validation_alias="CAIRN_LLM_LOCAL_BASE_URL"
    )
    llm_local_model: str | None = Field(default=None, validation_alias="CAIRN_LLM_LOCAL_MODEL")
    llm_hosted_base_url: str | None = Field(
        default=None, validation_alias="CAIRN_LLM_HOSTED_BASE_URL"
    )
    llm_hosted_model: str | None = Field(default=None, validation_alias="CAIRN_LLM_HOSTED_MODEL")
    llm_hosted_api_key: SecretStr | None = Field(
        default=None, validation_alias="CAIRN_LLM_HOSTED_API_KEY"
    )
    llm_hosted_provider_name: str = Field(
        default="hosted-openai-compatible",
        validation_alias="CAIRN_LLM_HOSTED_PROVIDER_NAME",
    )

    @model_validator(mode="before")
    @classmethod
    def _warn_legacy_prefix(cls, data: Any) -> Any:
        for old_key, new_key in _LEGACY_MAP.items():
            if (
                old_key in os.environ
                and new_key in os.environ
                and os.environ[old_key] != os.environ[new_key]
            ):
                warnings.warn(
                    f"Both {old_key} (deprecated) and {new_key} are set with different values; "
                    f"{new_key} takes precedence. Remove {old_key} to suppress this warning.",
                    UserWarning,
                    stacklevel=2,
                )
        return data


@lru_cache
def get_settings() -> Settings:
    return Settings()
