"""Optional live AnkiConnect integration tests.

Run with:
  ANKI_INTEGRATION=1 pytest -m integration
"""

from __future__ import annotations

import os

import pytest

from sprachapp_mcp.anki.ankiconnect import AnkiConnectProvider
from sprachapp_mcp.config import Settings, clear_settings_cache

pytestmark = pytest.mark.integration


@pytest.fixture()
def live_settings() -> Settings:
    if os.environ.get("ANKI_INTEGRATION") != "1":
        pytest.skip("Set ANKI_INTEGRATION=1 to run live AnkiConnect tests.")
    clear_settings_cache()
    return Settings()


def test_live_status(live_settings: Settings) -> None:
    with AnkiConnectProvider(live_settings) as provider:
        status = provider.status()
        assert status.connected is True
        assert isinstance(status.decks, list)
