"""Repository helpers for Anki persistence."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import (
    AnkiCard,
    AnkiNote,
    AnkiWordLink,
    GrammarPoint,
    SubtlexEntry,
    SyncRun,
    Word,
)


@dataclass(slots=True)
class UpsertStats:
    scanned: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    deactivated: int = 0
    mapping_errors: int = 0


class AnkiRepository:
    """Transactional persistence for Anki notes, cards, and links."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_note(self, note_id: int) -> AnkiNote | None:
        return self.session.get(AnkiNote, note_id)

    def get_card(self, card_id: int) -> AnkiCard | None:
        return self.session.get(AnkiCard, card_id)

    def list_active_note_ids(self, deck_name: str | None = None) -> set[int]:
        stmt = select(AnkiNote.note_id).where(AnkiNote.is_active.is_(True))
        if deck_name is not None:
            stmt = stmt.where(AnkiNote.deck_name == deck_name)
        return set(self.session.scalars(stmt).all())

    def list_active_card_ids(self, deck_name: str | None = None) -> set[int]:
        stmt = select(AnkiCard.card_id).where(AnkiCard.is_active.is_(True))
        if deck_name is not None:
            stmt = stmt.where(AnkiCard.deck_name == deck_name)
        return set(self.session.scalars(stmt).all())

    def upsert_note(self, payload: dict[str, Any]) -> str:
        """Insert or update a note. Returns 'new', 'updated', or 'unchanged'."""
        note_id = int(payload["note_id"])
        existing = self.get_note(note_id)
        now = datetime.now(UTC)

        if existing is None:
            note = AnkiNote(
                note_id=note_id,
                model_name=payload["model_name"],
                deck_name=payload["deck_name"],
                tags_json=payload.get("tags_json", []),
                fields_json=payload.get("fields_json", {}),
                modified_at=payload.get("modified_at"),
                synced_at=now,
                is_active=True,
                deleted_from_anki_at=None,
                chinese=payload.get("chinese"),
                meaning=payload.get("meaning"),
                pinyin=payload.get("pinyin"),
                mapping_error=payload.get("mapping_error"),
            )
            self.session.add(note)
            return "new"

        changed = False
        for field in (
            "model_name",
            "deck_name",
            "tags_json",
            "fields_json",
            "modified_at",
            "chinese",
            "meaning",
            "pinyin",
            "mapping_error",
        ):
            new_value = payload.get(field, getattr(existing, field))
            if getattr(existing, field) != new_value:
                setattr(existing, field, new_value)
                changed = True

        if not existing.is_active:
            existing.is_active = True
            existing.deleted_from_anki_at = None
            changed = True

        existing.synced_at = now
        return "updated" if changed else "unchanged"

    def upsert_card(self, payload: dict[str, Any]) -> str:
        """Insert or update a card. Returns 'new', 'updated', or 'unchanged'."""
        card_id = int(payload["card_id"])
        existing = self.get_card(card_id)
        now = datetime.now(UTC)

        if existing is None:
            card = AnkiCard(
                card_id=card_id,
                note_id=int(payload["note_id"]),
                deck_name=payload["deck_name"],
                queue=int(payload.get("queue", 0)),
                type=int(payload.get("type", 0)),
                due=int(payload.get("due", 0)),
                interval_days=int(payload.get("interval_days", 0)),
                ease_factor=int(payload.get("ease_factor", 0)),
                reps=int(payload.get("reps", 0)),
                lapses=int(payload.get("lapses", 0)),
                left=int(payload.get("left", 0)),
                odue=int(payload.get("odue", 0)),
                odid=int(payload.get("odid", 0)),
                modified_at=payload.get("modified_at"),
                synced_at=now,
                is_active=True,
                deleted_from_anki_at=None,
            )
            self.session.add(card)
            return "new"

        changed = False
        for field, key in (
            ("note_id", "note_id"),
            ("deck_name", "deck_name"),
            ("queue", "queue"),
            ("type", "type"),
            ("due", "due"),
            ("interval_days", "interval_days"),
            ("ease_factor", "ease_factor"),
            ("reps", "reps"),
            ("lapses", "lapses"),
            ("left", "left"),
            ("odue", "odue"),
            ("odid", "odid"),
            ("modified_at", "modified_at"),
        ):
            new_value = payload.get(key, getattr(existing, field))
            if field in {
                "note_id",
                "queue",
                "type",
                "due",
                "interval_days",
                "ease_factor",
                "reps",
                "lapses",
                "left",
                "odue",
                "odid",
            }:
                new_value = int(new_value)
            if getattr(existing, field) != new_value:
                setattr(existing, field, new_value)
                changed = True

        if not existing.is_active:
            existing.is_active = True
            existing.deleted_from_anki_at = None
            changed = True

        existing.synced_at = now
        return "updated" if changed else "unchanged"

    def deactivate_notes(self, note_ids: set[int]) -> int:
        if not note_ids:
            return 0
        now = datetime.now(UTC)
        count = 0
        for note_id in note_ids:
            note = self.get_note(note_id)
            if note is None or not note.is_active:
                continue
            note.is_active = False
            note.deleted_from_anki_at = now
            count += 1
        return count

    def deactivate_cards(self, card_ids: set[int]) -> int:
        if not card_ids:
            return 0
        now = datetime.now(UTC)
        count = 0
        for card_id in card_ids:
            card = self.get_card(card_id)
            if card is None or not card.is_active:
                continue
            card.is_active = False
            card.deleted_from_anki_at = now
            count += 1
        return count

    def get_word(self, normalized: str) -> Word | None:
        stmt = select(Word).where(Word.normalized == normalized)
        return self.session.scalars(stmt).first()

    def get_or_create_word(
        self,
        normalized: str,
        *,
        simplified: str | None = None,
        traditional: str | None = None,
        pinyin: str | None = None,
    ) -> tuple[Word, bool]:
        """Return the canonical word and whether it was newly created."""
        existing = self.get_word(normalized)
        if existing is not None:
            if traditional and not existing.traditional:
                existing.traditional = traditional
            if pinyin and not existing.pinyin:
                existing.pinyin = pinyin
            return existing, False

        word = Word(
            simplified=simplified or normalized,
            traditional=traditional,
            normalized=normalized,
            pinyin=pinyin,
        )
        self.session.add(word)
        self.session.flush()
        return word, True

    def ensure_word_id(self, word_key: str) -> int:
        word, _ = self.get_or_create_word(word_key, simplified=word_key)
        return word.id

    def upsert_word_link(
        self,
        *,
        word_key: str,
        note_id: int,
        card_id: int | None,
        mapping_confidence: float = 1.0,
        is_primary: bool = True,
    ) -> None:
        word_id = self.ensure_word_id(word_key)
        stmt = select(AnkiWordLink).where(
            AnkiWordLink.word_key == word_key,
            AnkiWordLink.note_id == note_id,
            AnkiWordLink.card_id == card_id,
        )
        existing = self.session.scalars(stmt).first()
        if existing is None:
            self.session.add(
                AnkiWordLink(
                    word_id=word_id,
                    word_key=word_key,
                    note_id=note_id,
                    card_id=card_id,
                    mapping_confidence=mapping_confidence,
                    is_primary=is_primary,
                )
            )
            return

        existing.word_id = word_id
        existing.mapping_confidence = mapping_confidence
        existing.is_primary = is_primary

    def create_sync_run(
        self,
        *,
        provider: str,
        mode: str,
        deck_filter: str | None,
    ) -> SyncRun:
        run = SyncRun(
            provider=provider,
            mode=mode,
            deck_filter=deck_filter,
            started_at=datetime.now(UTC),
        )
        self.session.add(run)
        self.session.flush()
        return run

    def finish_sync_run(
        self,
        run: SyncRun,
        *,
        success: bool,
        note_stats: UpsertStats,
        card_stats: UpsertStats,
        error_message: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> SyncRun:
        run.finished_at = datetime.now(UTC)
        run.success = success
        run.notes_scanned = note_stats.scanned
        run.notes_new = note_stats.new
        run.notes_updated = note_stats.updated
        run.notes_unchanged = note_stats.unchanged
        run.notes_deactivated = note_stats.deactivated
        run.mapping_errors = note_stats.mapping_errors
        run.cards_scanned = card_stats.scanned
        run.cards_new = card_stats.new
        run.cards_updated = card_stats.updated
        run.cards_unchanged = card_stats.unchanged
        run.cards_deactivated = card_stats.deactivated
        run.error_message = error_message
        run.details_json = details or {}
        self.session.flush()
        return run

    def get_last_successful_sync(self) -> SyncRun | None:
        stmt = (
            select(SyncRun)
            .where(SyncRun.success.is_(True))
            .order_by(SyncRun.finished_at.desc())
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def stats(self) -> dict[str, int]:
        notes_total = int(self.session.scalar(select(func.count(AnkiNote.note_id))) or 0)
        notes_active = int(
            self.session.scalar(
                select(func.count(AnkiNote.note_id)).where(AnkiNote.is_active.is_(True))
            )
            or 0
        )
        cards_total = int(self.session.scalar(select(func.count(AnkiCard.card_id))) or 0)
        cards_active = int(
            self.session.scalar(
                select(func.count(AnkiCard.card_id)).where(AnkiCard.is_active.is_(True))
            )
            or 0
        )
        mapping_errors = int(
            self.session.scalar(
                select(func.count(AnkiNote.note_id)).where(AnkiNote.mapping_error.is_not(None))
            )
            or 0
        )
        word_links = int(self.session.scalar(select(func.count(AnkiWordLink.id))) or 0)
        unique_words = int(
            self.session.scalar(select(func.count(func.distinct(AnkiWordLink.word_id)))) or 0
        )
        subtlex_entries = int(self.session.scalar(select(func.count(SubtlexEntry.word_id))) or 0)
        grammar_points = int(self.session.scalar(select(func.count(GrammarPoint.id))) or 0)
        grammar_structures = int(
            self.session.scalar(
                select(func.count(GrammarPoint.id)).where(GrammarPoint.kind == "structure")
            )
            or 0
        )
        return {
            "notes_active": notes_active,
            "notes_total": notes_total,
            "cards_active": cards_active,
            "cards_total": cards_total,
            "word_links": word_links,
            "unique_words": unique_words,
            "subtlex_entries": subtlex_entries,
            "grammar_points": grammar_points,
            "grammar_structures": grammar_structures,
            "mapping_errors": mapping_errors,
        }
