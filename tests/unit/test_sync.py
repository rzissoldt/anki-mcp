"""Tests for Anki sync orchestration with FakeAnkiProvider."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import AnkiCard, AnkiNote, AnkiWordLink


def test_initial_sync_idempotent(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese", "Other"],
        notes=sample_notes,
        cards=sample_cards,
    )
    service = AnkiSyncService(provider, session, settings)

    first = service.sync(mode="full")
    session.commit()
    assert first.success
    assert first.notes_new == 3
    assert first.cards_new == 4
    assert first.mapping_errors == 1

    second = service.sync(mode="full")
    session.commit()
    assert second.success
    assert second.notes_new == 0
    assert second.notes_unchanged == 3
    assert second.cards_new == 0
    assert second.cards_unchanged == 4

    notes = session.scalars(select(AnkiNote).where(AnkiNote.is_active.is_(True))).all()
    assert {n.chinese for n in notes if n.chinese} == {"比赛", "参加"}

    links = session.scalars(select(AnkiWordLink)).all()
    # note 1 has two cards, note 2 one card; note 3 has no chinese so no links
    assert len(links) == 3
    assert {link.word_key for link in links} == {"比赛", "参加"}


def test_update_and_soft_delete(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes,
        cards=sample_cards,
    )
    service = AnkiSyncService(provider, session, settings)
    service.sync(mode="full")
    session.commit()

    updated_note = AnkiNoteInfo(
        note_id=1,
        model_name="Chinese Vocabulary",
        deck_name="Chinese",
        tags=["hsk3", "sport"],
        fields={"Hanzi": "比赛", "German": "Wettkampf / Spiel", "Pinyin": "bǐsài"},
        modified_at=200,
    )
    provider.set_notes([updated_note, sample_notes[1]])
    provider.set_cards([c for c in sample_cards if c.note_id != 3])

    result = service.sync(mode="full")
    session.commit()
    assert result.success
    assert result.notes_updated >= 1
    assert result.notes_deactivated == 1
    assert result.cards_deactivated == 1

    note1 = session.get(AnkiNote, 1)
    assert note1 is not None
    assert note1.meaning == "Wettkampf / Spiel"

    note3 = session.get(AnkiNote, 3)
    assert note3 is not None
    assert note3.is_active is False
    assert note3.deleted_from_anki_at is not None

    card31 = session.get(AnkiCard, 31)
    assert card31 is not None
    assert card31.is_active is False


def test_deck_filter(
    session: Session,
    settings: Settings,
) -> None:
    notes = [
        AnkiNoteInfo(
            note_id=10,
            model_name="Chinese Vocabulary",
            deck_name="Chinese",
            tags=[],
            fields={"Hanzi": "朋友", "German": "Freund", "Pinyin": "péngyou"},
        ),
        AnkiNoteInfo(
            note_id=20,
            model_name="Chinese Vocabulary",
            deck_name="Japanese",
            tags=[],
            fields={"Hanzi": "友達", "German": "Freund", "Pinyin": ""},
        ),
    ]
    cards = [
        AnkiCardInfo(
            card_id=100,
            note_id=10,
            deck_name="Chinese",
            queue=2,
            type=2,
            due=1,
            interval_days=1,
            ease_factor=2500,
            reps=1,
            lapses=0,
        ),
        AnkiCardInfo(
            card_id=200,
            note_id=20,
            deck_name="Japanese",
            queue=2,
            type=2,
            due=1,
            interval_days=1,
            ease_factor=2500,
            reps=1,
            lapses=0,
        ),
    ]
    provider = FakeAnkiProvider(decks=["Chinese", "Japanese"], notes=notes, cards=cards)
    result = AnkiSyncService(provider, session, settings).sync(deck="Chinese", mode="full")
    session.commit()
    assert result.success
    assert result.notes_scanned == 1
    assert result.cards_scanned == 1
    assert session.get(AnkiNote, 10) is not None
    assert session.get(AnkiNote, 20) is None


def test_offline_provider_returns_error(
    session: Session,
    settings: Settings,
) -> None:
    provider = FakeAnkiProvider(connected=False)
    result = AnkiSyncService(provider, session, settings).sync(mode="full")
    assert result.success is False
    assert result.error_code == "ANKI_UNAVAILABLE"


def test_multiple_cards_same_word_share_word_id(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes[:1],
        cards=[c for c in sample_cards if c.note_id == 1],
    )
    AnkiSyncService(provider, session, settings).sync(mode="full")
    session.commit()
    links = session.scalars(select(AnkiWordLink).where(AnkiWordLink.word_key == "比赛")).all()
    assert len(links) == 2
    assert links[0].word_id == links[1].word_id
