"""Anki synchronization orchestration."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from sprachapp_mcp.anki.mapping import NoteFieldMapper
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo, AnkiProvider
from sprachapp_mcp.config import Settings, get_settings
from sprachapp_mcp.db.repository import AnkiRepository, UpsertStats
from sprachapp_mcp.errors import AnkiConfigError, AnkiUnavailableError, MappingError, SprachAppError

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SyncResult:
    success: bool
    mode: str
    deck: str | None
    provider: str
    notes_scanned: int = 0
    cards_scanned: int = 0
    notes_new: int = 0
    notes_updated: int = 0
    notes_unchanged: int = 0
    notes_deactivated: int = 0
    cards_new: int = 0
    cards_updated: int = 0
    cards_unchanged: int = 0
    cards_deactivated: int = 0
    mapping_errors: int = 0
    decks: list[str] = field(default_factory=list)
    error: str | None = None
    error_code: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AnkiSyncService:
    """Import and upsert Anki notes/cards into the local database."""

    def __init__(
        self,
        provider: AnkiProvider,
        session: Session,
        settings: Settings | None = None,
        mapper: NoteFieldMapper | None = None,
    ) -> None:
        self.provider = provider
        self.session = session
        self.settings = settings or get_settings()
        self.mapper = mapper or NoteFieldMapper(self.settings)
        self.repo = AnkiRepository(session)

    def sync(
        self,
        *,
        deck: str | None = None,
        mode: str = "incremental",
    ) -> SyncResult:
        """Synchronize vocabulary from Anki.

        Modes:
        - full: full metadata pull + soft-delete missing items in scope
        - incremental: same safe upsert path for MVP (AnkiConnect has no reliable change feed)
        """
        if mode not in {"full", "incremental"}:
            raise AnkiConfigError(f"Unsupported sync mode: {mode}")

        selected_deck = deck if deck is not None else self.settings.anki_deck_filter
        note_stats = UpsertStats()
        card_stats = UpsertStats()
        run = self.repo.create_sync_run(
            provider=self.provider.name,
            mode=mode,
            deck_filter=selected_deck,
        )

        try:
            status = self.provider.status()
            if not status.connected:
                raise AnkiUnavailableError(
                    status.message or "Could not connect to configured Anki provider."
                )

            decks = self.provider.list_decks()
            if selected_deck and selected_deck not in decks:
                available = ", ".join(decks) or "(none)"
                raise AnkiConfigError(
                    f"Deck '{selected_deck}' not found. Available decks: {available}"
                )

            note_ids = self.provider.find_notes(selected_deck)
            card_ids = self.provider.find_cards(selected_deck)
            notes = self.provider.get_notes(note_ids)
            cards = self.provider.get_cards(card_ids)

            deck_by_note = _deck_names_from_cards(cards)
            notes = [_with_deck(note, deck_by_note) for note in notes]

            note_stats.scanned = len(notes)
            card_stats.scanned = len(cards)

            for note in notes:
                outcome, had_mapping_error = self._upsert_note(note)
                if outcome == "new":
                    note_stats.new += 1
                elif outcome == "updated":
                    note_stats.updated += 1
                else:
                    note_stats.unchanged += 1
                if had_mapping_error:
                    note_stats.mapping_errors += 1

            # Pending notes must be flushed before session.get() can see them.
            self.session.flush()

            for card in cards:
                outcome = self._upsert_card(card)
                if outcome == "new":
                    card_stats.new += 1
                elif outcome == "updated":
                    card_stats.updated += 1
                else:
                    card_stats.unchanged += 1

            self.session.flush()

            for card in cards:
                stored_note = self.repo.get_note(card.note_id)
                if stored_note is not None and stored_note.chinese:
                    self.repo.upsert_word_link(
                        word_key=stored_note.chinese,
                        note_id=card.note_id,
                        card_id=card.card_id,
                        mapping_confidence=0.0 if stored_note.mapping_error else 1.0,
                        is_primary=True,
                    )

            if mode == "full":
                missing_notes = self.repo.list_active_note_ids(selected_deck) - set(note_ids)
                missing_cards = self.repo.list_active_card_ids(selected_deck) - set(card_ids)
                note_stats.deactivated = self.repo.deactivate_notes(missing_notes)
                card_stats.deactivated = self.repo.deactivate_cards(missing_cards)

            self.repo.finish_sync_run(
                run,
                success=True,
                note_stats=note_stats,
                card_stats=card_stats,
                details={"decks": decks},
            )
            self.session.flush()

            logger.info(
                "Anki sync completed mode=%s deck=%s notes=%s cards=%s mapping_errors=%s",
                mode,
                selected_deck,
                note_stats.scanned,
                card_stats.scanned,
                note_stats.mapping_errors,
            )

            return SyncResult(
                success=True,
                mode=mode,
                deck=selected_deck,
                provider=self.provider.name,
                notes_scanned=note_stats.scanned,
                cards_scanned=card_stats.scanned,
                notes_new=note_stats.new,
                notes_updated=note_stats.updated,
                notes_unchanged=note_stats.unchanged,
                notes_deactivated=note_stats.deactivated,
                cards_new=card_stats.new,
                cards_updated=card_stats.updated,
                cards_unchanged=card_stats.unchanged,
                cards_deactivated=card_stats.deactivated,
                mapping_errors=note_stats.mapping_errors,
                decks=decks,
            )
        except SprachAppError as exc:
            self.repo.finish_sync_run(
                run,
                success=False,
                note_stats=note_stats,
                card_stats=card_stats,
                error_message=exc.message,
            )
            self.session.flush()
            logger.error("Anki sync failed: %s", exc.message)
            return SyncResult(
                success=False,
                mode=mode,
                deck=selected_deck,
                provider=self.provider.name,
                notes_scanned=note_stats.scanned,
                cards_scanned=card_stats.scanned,
                notes_new=note_stats.new,
                notes_updated=note_stats.updated,
                notes_unchanged=note_stats.unchanged,
                notes_deactivated=note_stats.deactivated,
                cards_new=card_stats.new,
                cards_updated=card_stats.updated,
                cards_unchanged=card_stats.unchanged,
                cards_deactivated=card_stats.deactivated,
                mapping_errors=note_stats.mapping_errors,
                error=exc.message,
                error_code=exc.code,
            )

    def _upsert_note(self, note: AnkiNoteInfo) -> tuple[str, bool]:
        chinese = None
        meaning = None
        pinyin = None
        mapping_error = None
        try:
            mapped = self.mapper.map_note(note)
            chinese = mapped.chinese
            meaning = mapped.meaning
            pinyin = mapped.pinyin
        except MappingError as exc:
            mapping_error = exc.message
            logger.warning(mapping_error)

        payload = {
            "note_id": note.note_id,
            "model_name": note.model_name,
            "deck_name": note.deck_name or "Unknown",
            "tags_json": note.tags,
            "fields_json": note.fields,
            "modified_at": note.modified_at,
            "chinese": chinese,
            "meaning": meaning,
            "pinyin": pinyin,
            "mapping_error": mapping_error,
        }
        outcome = self.repo.upsert_note(payload)
        return outcome, mapping_error is not None

    def _upsert_card(self, card: AnkiCardInfo) -> str:
        payload = {
            "card_id": card.card_id,
            "note_id": card.note_id,
            "deck_name": card.deck_name,
            "queue": card.queue,
            "type": card.type,
            "due": card.due,
            "interval_days": card.interval_days,
            "ease_factor": card.ease_factor,
            "reps": card.reps,
            "lapses": card.lapses,
            "left": card.left,
            "odue": card.odue,
            "odid": card.odid,
            "modified_at": card.modified_at,
        }
        return self.repo.upsert_card(payload)


def _deck_names_from_cards(cards: list[AnkiCardInfo]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for card in cards:
        if card.note_id not in mapping and card.deck_name:
            mapping[card.note_id] = card.deck_name
    return mapping


def _with_deck(note: AnkiNoteInfo, deck_by_note: dict[int, str]) -> AnkiNoteInfo:
    if note.deck_name:
        return note
    deck = deck_by_note.get(note.note_id, "Unknown")
    return AnkiNoteInfo(
        note_id=note.note_id,
        model_name=note.model_name,
        deck_name=deck,
        tags=note.tags,
        fields=note.fields,
        modified_at=note.modified_at,
    )
