"""AnkiConnect HTTP adapter."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from sprachapp_mcp.anki.provider import (
    AnkiCardInfo,
    AnkiConnectionStatus,
    AnkiNoteInfo,
)
from sprachapp_mcp.config import Settings, get_settings
from sprachapp_mcp.errors import AnkiProtocolError, AnkiUnavailableError

logger = logging.getLogger(__name__)


class AnkiConnectProvider:
    """HTTP client for the AnkiConnect add-on API."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.settings.anki_connect_url.rstrip("/"),
            timeout=self.settings.anki_connect_timeout_seconds,
        )

    @property
    def name(self) -> str:
        return "ankiconnect"

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> AnkiConnectProvider:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def invoke(self, action: str, **params: Any) -> Any:
        payload: dict[str, Any] = {"action": action, "version": 6, "params": params}
        if self.settings.anki_api_key:
            payload["key"] = self.settings.anki_api_key

        try:
            response = self._client.post("/", json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise AnkiUnavailableError(
                f"Could not connect to AnkiConnect at {self.settings.anki_connect_url}."
            ) from exc

        try:
            body = response.json()
        except ValueError as exc:
            raise AnkiProtocolError("AnkiConnect returned non-JSON response.") from exc

        if not isinstance(body, dict):
            raise AnkiProtocolError("AnkiConnect returned unexpected payload type.")

        error = body.get("error")
        if error:
            raise AnkiProtocolError(f"AnkiConnect error for action '{action}': {error}")

        return body.get("result")

    def status(self) -> AnkiConnectionStatus:
        try:
            version = self.invoke("version")
            decks = self.list_decks()
            return AnkiConnectionStatus(
                connected=True,
                provider=self.name,
                version=str(version),
                decks=decks,
            )
        except AnkiUnavailableError as exc:
            return AnkiConnectionStatus(
                connected=False,
                provider=self.name,
                message=exc.message,
            )
        except AnkiProtocolError as exc:
            return AnkiConnectionStatus(
                connected=False,
                provider=self.name,
                message=exc.message,
            )

    def list_decks(self) -> list[str]:
        result = self.invoke("deckNames")
        if not isinstance(result, list):
            raise AnkiProtocolError("deckNames did not return a list.")
        return [str(name) for name in result]

    def find_notes(self, deck: str | None = None) -> list[int]:
        query = f'deck:"{deck}"' if deck else ""
        result = self.invoke("findNotes", query=query)
        if not isinstance(result, list):
            raise AnkiProtocolError("findNotes did not return a list.")
        return [int(note_id) for note_id in result]

    def get_notes(self, note_ids: list[int]) -> list[AnkiNoteInfo]:
        if not note_ids:
            return []

        notes: list[AnkiNoteInfo] = []
        for chunk in _chunks(note_ids, self.settings.anki_batch_size):
            result = self.invoke("notesInfo", notes=chunk)
            if not isinstance(result, list):
                raise AnkiProtocolError("notesInfo did not return a list.")
            for item in result:
                notes.append(self._parse_note(item))
        return notes

    def find_cards(self, deck: str | None = None) -> list[int]:
        query = f'deck:"{deck}"' if deck else ""
        result = self.invoke("findCards", query=query)
        if not isinstance(result, list):
            raise AnkiProtocolError("findCards did not return a list.")
        return [int(card_id) for card_id in result]

    def get_cards(self, card_ids: list[int]) -> list[AnkiCardInfo]:
        if not card_ids:
            return []

        cards: list[AnkiCardInfo] = []
        for chunk in _chunks(card_ids, self.settings.anki_batch_size):
            result = self.invoke("cardsInfo", cards=chunk)
            if not isinstance(result, list):
                raise AnkiProtocolError("cardsInfo did not return a list.")
            for item in result:
                cards.append(self._parse_card(item))
        return cards

    def _parse_note(self, item: Any) -> AnkiNoteInfo:
        if not isinstance(item, dict):
            raise AnkiProtocolError("Invalid note payload from AnkiConnect.")

        fields_raw = item.get("fields", {})
        fields: dict[str, str] = {}
        if isinstance(fields_raw, dict):
            for name, value in fields_raw.items():
                if isinstance(value, dict):
                    fields[str(name)] = str(value.get("value", ""))
                else:
                    fields[str(name)] = str(value)

        tags = item.get("tags") or []
        if not isinstance(tags, list):
            tags = []

        return AnkiNoteInfo(
            note_id=int(item["noteId"]),
            model_name=str(item.get("modelName", "")),
            # notesInfo does not always include deck; filled later from cards when missing
            deck_name=str(item.get("deckName", "")),
            tags=[str(tag) for tag in tags],
            fields=fields,
            modified_at=_optional_int(item.get("mod")),
        )

    def _parse_card(self, item: Any) -> AnkiCardInfo:
        if not isinstance(item, dict):
            raise AnkiProtocolError("Invalid card payload from AnkiConnect.")

        return AnkiCardInfo(
            card_id=int(item["cardId"]),
            note_id=int(item["note"]),
            deck_name=str(item.get("deckName", "")),
            queue=int(item.get("queue", 0)),
            type=int(item.get("type", 0)),
            due=int(item.get("due", 0)),
            interval_days=int(item.get("interval", 0)),
            ease_factor=int(item.get("factor", 0)),
            reps=int(item.get("reps", 0)),
            lapses=int(item.get("lapses", 0)),
            left=int(item.get("left", 0)),
            odue=int(item.get("odue", 0)),
            odid=int(item.get("odid", 0)),
            modified_at=_optional_int(item.get("mod")),
            raw=dict(item),
        )


def _chunks(values: list[int], size: int) -> list[list[int]]:
    if size <= 0:
        size = 50
    return [values[i : i + size] for i in range(0, len(values), size)]


def _optional_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
