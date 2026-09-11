"""Shared pytest fixtures."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.config import Settings, clear_settings_cache
from sprachapp_mcp.db.schema import create_all
from sprachapp_mcp.db.session import init_db, reset_db_state


@pytest.fixture()
def settings(tmp_path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("SPRACHAPP_DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("ANKI_DECK_FILTER", "Chinese")
    monkeypatch.setenv("ANKI_CONNECT_URL", "http://127.0.0.1:8765")
    monkeypatch.setenv("SPRACHAPP_LOG_LEVEL", "WARNING")
    clear_settings_cache()
    cfg = Settings()
    yield cfg
    clear_settings_cache()
    reset_db_state()


@pytest.fixture()
def session(settings: Settings) -> Session:
    engine = init_db(settings)
    create_all(engine)
    from sprachapp_mcp.db.session import get_session_factory

    db = get_session_factory()()
    try:
        yield db
        db.commit()
    finally:
        db.close()
        reset_db_state()


@pytest.fixture()
def sample_notes() -> list[AnkiNoteInfo]:
    return [
        AnkiNoteInfo(
            note_id=1,
            model_name="Chinese Vocabulary",
            deck_name="Chinese",
            tags=["hsk3"],
            fields={
                "Hanzi": "比赛",
                "German": "Wettkampf",
                "Pinyin": "bǐsài",
            },
            modified_at=100,
        ),
        AnkiNoteInfo(
            note_id=2,
            model_name="Chinese Vocabulary",
            deck_name="Chinese",
            tags=["hsk3"],
            fields={
                "Hanzi": "<b>参加</b>",
                "Meaning": "teilnehmen",
                "Pinyin": "cānjiā",
            },
            modified_at=101,
        ),
        AnkiNoteInfo(
            note_id=3,
            model_name="Basic",
            deck_name="Chinese",
            tags=[],
            fields={"Question": "hello", "Answer": "world"},
            modified_at=102,
        ),
    ]


@pytest.fixture()
def sample_cards() -> list[AnkiCardInfo]:
    return [
        AnkiCardInfo(
            card_id=11,
            note_id=1,
            deck_name="Chinese",
            queue=2,
            type=2,
            due=10,
            interval_days=5,
            ease_factor=2500,
            reps=4,
            lapses=0,
            modified_at=100,
        ),
        AnkiCardInfo(
            card_id=12,
            note_id=1,
            deck_name="Chinese",
            queue=2,
            type=2,
            due=12,
            interval_days=3,
            ease_factor=2400,
            reps=2,
            lapses=1,
            modified_at=100,
        ),
        AnkiCardInfo(
            card_id=21,
            note_id=2,
            deck_name="Chinese",
            queue=2,
            type=2,
            due=20,
            interval_days=15,
            ease_factor=2600,
            reps=8,
            lapses=0,
            modified_at=101,
        ),
        AnkiCardInfo(
            card_id=31,
            note_id=3,
            deck_name="Chinese",
            queue=0,
            type=0,
            due=1,
            interval_days=0,
            ease_factor=0,
            reps=0,
            lapses=0,
            modified_at=102,
        ),
    ]
