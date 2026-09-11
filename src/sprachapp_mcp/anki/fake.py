"""In-memory Anki provider for unit tests."""

from __future__ import annotations

from sprachapp_mcp.anki.provider import (
    AnkiCardInfo,
    AnkiConnectionStatus,
    AnkiNoteInfo,
)
from sprachapp_mcp.errors import AnkiUnavailableError


class FakeAnkiProvider:
    """Deterministic AnkiProvider used by unit tests."""

    def __init__(
        self,
        *,
        decks: list[str] | None = None,
        notes: list[AnkiNoteInfo] | None = None,
        cards: list[AnkiCardInfo] | None = None,
        connected: bool = True,
        version: str = "6",
    ) -> None:
        self._decks = decks or []
        self._notes = {note.note_id: note for note in (notes or [])}
        self._cards = {card.card_id: card for card in (cards or [])}
        self.connected = connected
        self.version = version

    @property
    def name(self) -> str:
        return "fake"

    def status(self) -> AnkiConnectionStatus:
        if not self.connected:
            return AnkiConnectionStatus(
                connected=False,
                provider=self.name,
                message="Could not connect to configured Anki provider.",
            )
        return AnkiConnectionStatus(
            connected=True,
            provider=self.name,
            version=self.version,
            decks=self.list_decks(),
        )

    def list_decks(self) -> list[str]:
        self._ensure_connected()
        return list(self._decks)

    def find_notes(self, deck: str | None = None) -> list[int]:
        self._ensure_connected()
        if deck is None:
            return list(self._notes)
        return [
            note_id
            for note_id, note in self._notes.items()
            if note.deck_name == deck or note.deck_name.startswith(f"{deck}::")
        ]

    def get_notes(self, note_ids: list[int]) -> list[AnkiNoteInfo]:
        self._ensure_connected()
        return [self._notes[note_id] for note_id in note_ids if note_id in self._notes]

    def find_cards(self, deck: str | None = None) -> list[int]:
        self._ensure_connected()
        if deck is None:
            return list(self._cards)
        return [
            card_id
            for card_id, card in self._cards.items()
            if card.deck_name == deck or card.deck_name.startswith(f"{deck}::")
        ]

    def get_cards(self, card_ids: list[int]) -> list[AnkiCardInfo]:
        self._ensure_connected()
        return [self._cards[card_id] for card_id in card_ids if card_id in self._cards]

    def set_notes(self, notes: list[AnkiNoteInfo]) -> None:
        self._notes = {note.note_id: note for note in notes}

    def set_cards(self, cards: list[AnkiCardInfo]) -> None:
        self._cards = {card.card_id: card for card in cards}

    def remove_note(self, note_id: int) -> None:
        self._notes.pop(note_id, None)
        self._cards = {
            card_id: card for card_id, card in self._cards.items() if card.note_id != note_id
        }

    def remove_card(self, card_id: int) -> None:
        self._cards.pop(card_id, None)

    def _ensure_connected(self) -> None:
        if not self.connected:
            raise AnkiUnavailableError("Could not connect to configured Anki provider.")
