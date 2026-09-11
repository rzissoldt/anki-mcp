"""Tests for AnkiConnect HTTP adapter with mocked responses."""

from __future__ import annotations

import httpx
import pytest
import respx

from sprachapp_mcp.anki.ankiconnect import AnkiConnectProvider
from sprachapp_mcp.config import Settings
from sprachapp_mcp.errors import AnkiProtocolError, AnkiUnavailableError


@respx.mock
def test_status_and_list_decks(settings: Settings) -> None:
    route = respx.post("http://127.0.0.1:8765/").mock(
        side_effect=[
            httpx.Response(200, json={"result": 6, "error": None}),
            httpx.Response(200, json={"result": ["Chinese", "Other"], "error": None}),
            httpx.Response(200, json={"result": ["Chinese", "Other"], "error": None}),
        ]
    )
    with AnkiConnectProvider(settings) as provider:
        status = provider.status()
        assert status.connected is True
        assert status.version == "6"
        assert status.decks == ["Chinese", "Other"]
        decks = provider.list_decks()
        assert decks == ["Chinese", "Other"]
    assert route.call_count == 3


@respx.mock
def test_notes_and_cards_batching(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANKI_BATCH_SIZE", "2")
    from sprachapp_mcp.config import clear_settings_cache

    clear_settings_cache()
    settings = Settings()

    def responder(request: httpx.Request) -> httpx.Response:
        body = request.read()
        import json

        payload = json.loads(body)
        action = payload["action"]
        if action == "notesInfo":
            notes = payload["params"]["notes"]
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "noteId": note_id,
                            "modelName": "Chinese Vocabulary",
                            "tags": [],
                            "fields": {
                                "Hanzi": {"value": f"词{note_id}", "order": 0},
                                "German": {"value": f"word{note_id}", "order": 1},
                            },
                        }
                        for note_id in notes
                    ],
                    "error": None,
                },
            )
        if action == "cardsInfo":
            cards = payload["params"]["cards"]
            return httpx.Response(
                200,
                json={
                    "result": [
                        {
                            "cardId": card_id,
                            "note": card_id // 10,
                            "deckName": "Chinese",
                            "queue": 2,
                            "type": 2,
                            "due": 1,
                            "interval": 3,
                            "factor": 2500,
                            "reps": 2,
                            "lapses": 0,
                            "left": 0,
                            "odue": 0,
                            "odid": 0,
                        }
                        for card_id in cards
                    ],
                    "error": None,
                },
            )
        return httpx.Response(200, json={"result": None, "error": f"unexpected {action}"})

    respx.post("http://127.0.0.1:8765/").mock(side_effect=responder)

    with AnkiConnectProvider(settings) as provider:
        notes = provider.get_notes([1, 2, 3])
        cards = provider.get_cards([10, 20, 30])
        assert len(notes) == 3
        assert notes[0].fields["Hanzi"] == "词1"
        assert len(cards) == 3
        assert cards[0].interval_days == 3


@respx.mock
def test_protocol_error(settings: Settings) -> None:
    respx.post("http://127.0.0.1:8765/").mock(
        return_value=httpx.Response(200, json={"result": None, "error": "unsupported action"})
    )
    with AnkiConnectProvider(settings) as provider:
        with pytest.raises(AnkiProtocolError):
            provider.list_decks()


@respx.mock
def test_unavailable(settings: Settings) -> None:
    respx.post("http://127.0.0.1:8765/").mock(side_effect=httpx.ConnectError("boom"))
    with AnkiConnectProvider(settings) as provider:
        with pytest.raises(AnkiUnavailableError):
            provider.list_decks()
        status = provider.status()
        assert status.connected is False
