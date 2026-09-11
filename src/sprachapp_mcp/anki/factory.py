"""Factory helpers for Anki providers."""

from __future__ import annotations

from sprachapp_mcp.anki.ankiconnect import AnkiConnectProvider
from sprachapp_mcp.anki.provider import AnkiProvider
from sprachapp_mcp.config import Settings, get_settings
from sprachapp_mcp.errors import AnkiConfigError


def create_anki_provider(settings: Settings | None = None) -> AnkiProvider:
    cfg = settings or get_settings()
    if cfg.anki_provider == "ankiconnect":
        return AnkiConnectProvider(cfg)
    raise AnkiConfigError(f"Unsupported ANKI_PROVIDER: {cfg.anki_provider}")
