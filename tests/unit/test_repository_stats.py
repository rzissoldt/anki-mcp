"""Tests for AnkiRepository aggregate stats queries."""

from __future__ import annotations

from sqlalchemy.orm import Session

from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import AnkiCard, AnkiNote
from sprachapp_mcp.db.repository import AnkiRepository


def test_anki_repository_stats_use_sql_counts(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes[:2],
        cards=[card for card in sample_cards if card.note_id in {1, 2}],
    )
    result = AnkiSyncService(provider, session, settings).sync(mode="full")
    assert result.success

    note = session.get(AnkiNote, 1)
    assert note is not None
    note.mapping_error = "broken"
    card = session.get(AnkiCard, 11)
    assert card is not None
    card.is_active = False
    session.flush()

    stats = AnkiRepository(session).stats()
    assert stats["notes_total"] == 2
    assert stats["notes_active"] == 2
    assert stats["cards_total"] == 3
    assert stats["cards_active"] == 2
    assert stats["mapping_errors"] == 1
    assert stats["word_links"] >= 2
    assert stats["unique_words"] >= 2
