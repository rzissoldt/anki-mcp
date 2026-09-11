"""Abstract Anki provider protocol and shared DTOs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(slots=True)
class AnkiConnectionStatus:
    connected: bool
    provider: str
    version: str | None = None
    message: str | None = None
    decks: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AnkiNoteInfo:
    note_id: int
    model_name: str
    deck_name: str
    tags: list[str]
    fields: dict[str, str]
    modified_at: int | None = None


@dataclass(slots=True)
class AnkiCardInfo:
    card_id: int
    note_id: int
    deck_name: str
    queue: int
    type: int
    due: int
    interval_days: int
    ease_factor: int
    reps: int
    lapses: int
    left: int = 0
    odue: int = 0
    odid: int = 0
    modified_at: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class AnkiProvider(Protocol):
    """Transport-agnostic Anki data source."""

    @property
    def name(self) -> str:
        """Provider identifier, e.g. 'ankiconnect'."""

    def status(self) -> AnkiConnectionStatus:
        """Check connectivity and return basic metadata."""

    def list_decks(self) -> list[str]:
        """Return available deck names."""

    def find_notes(self, deck: str | None = None) -> list[int]:
        """Return note IDs, optionally filtered by deck."""

    def get_notes(self, note_ids: list[int]) -> list[AnkiNoteInfo]:
        """Fetch note details for the given IDs."""

    def find_cards(self, deck: str | None = None) -> list[int]:
        """Return card IDs, optionally filtered by deck."""

    def get_cards(self, card_ids: list[int]) -> list[AnkiCardInfo]:
        """Fetch card/scheduling details for the given IDs."""
