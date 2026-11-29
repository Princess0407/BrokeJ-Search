import os
import warnings
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import AliasChoices, Field, model_validator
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
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(
        default="sqlite:///./data/brokej.db",
        validation_alias=AliasChoices("CAIRN_DATABASE_URL", "BROKEJ_DATABASE_URL"),
    )
    source_storage: Path = Field(
        default=Path("./data/sources"),
        validation_alias=AliasChoices("CAIRN_SOURCE_STORAGE", "BROKEJ_SOURCE_STORAGE"),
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
