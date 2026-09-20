"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _split_csv(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [item.strip() for item in value if item.strip()]
    return [part.strip() for part in value.split(",") if part.strip()]


class Settings(BaseSettings):
    """Runtime settings for SprachApp MCP."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    anki_provider: str = Field(default="ankiconnect", alias="ANKI_PROVIDER")
    anki_connect_url: str = Field(
        default="http://127.0.0.1:8765",
        alias="ANKI_CONNECT_URL",
    )
    anki_connect_timeout_seconds: float = Field(
        default=10.0,
        alias="ANKI_CONNECT_TIMEOUT_SECONDS",
    )
    anki_deck_filter: str | None = Field(default="Chinese", alias="ANKI_DECK_FILTER")
    anki_api_key: str | None = Field(default=None, alias="ANKI_API_KEY")
    anki_sync_on_start: bool = Field(default=False, alias="ANKI_SYNC_ON_START")
    anki_batch_size: int = Field(default=50, alias="ANKI_BATCH_SIZE")

    # NoDecode: allow comma-separated values in .env instead of JSON arrays
    anki_field_chinese: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["Hanzi", "Chinese", "Expression", "Simplified", "Front"],
        alias="ANKI_FIELD_CHINESE",
    )
    anki_field_meaning: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["Meaning", "German", "English", "Definition", "Back"],
        alias="ANKI_FIELD_MEANING",
    )
    anki_field_pinyin: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["Pinyin", "Reading", "Pronunciation"],
        alias="ANKI_FIELD_PINYIN",
    )

    database_url: str = Field(
        default="sqlite:///./data/app.db",
        alias="SPRACHAPP_DATABASE_URL",
    )
    subtlex_path: Path | None = Field(default=None, alias="SUBTLEX_PATH")
    hownet_data_dir: Path = Field(default=Path("./data/hownet"), alias="HOWNET_DATA_DIR")
    hsk_grammar_dir: Path = Field(
        default=Path("./data/hsk_grammar"),
        alias="HSK_GRAMMAR_DIR",
    )
    log_level: str = Field(default="INFO", alias="SPRACHAPP_LOG_LEVEL")

    api_host: str = Field(default="127.0.0.1", alias="SPRACHAPP_API_HOST")
    api_port: int = Field(default=8780, alias="SPRACHAPP_API_PORT")
    api_cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"],
        alias="SPRACHAPP_API_CORS_ORIGINS",
    )

    @field_validator(
        "anki_field_chinese",
        "anki_field_meaning",
        "anki_field_pinyin",
        "api_cors_origins",
        mode="before",
    )
    @classmethod
    def parse_csv_fields(cls, value: object) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            return _split_csv(value)
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise TypeError(f"Unsupported field mapping value: {value!r}")

    @field_validator("anki_deck_filter", "anki_api_key", "subtlex_path", mode="before")
    @classmethod
    def empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def database_path(self) -> Path | None:
        """Return filesystem path for SQLite URLs, else None."""
        if self.database_url.startswith("sqlite:///"):
            raw = self.database_url.removeprefix("sqlite:///")
            return Path(raw)
        return None


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached settings (useful in tests)."""
    get_settings.cache_clear()
