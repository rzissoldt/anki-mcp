"""Tests for practice evaluation persistence and Anki word lookup."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import (
    GrammarPoint,
    PracticeEvaluation,
    PracticeStructureScore,
    PracticeWordScore,
)
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.practice.contracts import (
    RecordPracticeEvaluationRequest,
    WordScoreInput,
)
from sprachapp_mcp.practice.service import PracticeService

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def _sync_sample(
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
    assert AnkiSyncService(provider, session, settings).sync(mode="full").success
    session.commit()


def test_record_practice_evaluation_persists_recognition_scores(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _sync_sample(session, settings, sample_notes, sample_cards)
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()
    grammar_id = session.scalars(select(GrammarPoint.id)).first()
    assert grammar_id is not None

    response = PracticeService(session).record(
        RecordPracticeEvaluationRequest(
            mode="recognition",
            source_text="我的朋友参加了一个比赛。",
            user_response="Mein Freund hat an einem Wettkampf teilgenommen.",
            word_scores=[
                WordScoreInput(word="朋友", score=1),
                WordScoreInput(word="参加", score=2),
                WordScoreInput(word="比赛", score=2),
                WordScoreInput(word="未知词", score=0),
            ],
            structure_score=1,
            grammar_point_ids=[grammar_id, 999_999],
        )
    )
    session.commit()

    assert response.evaluation_id > 0
    assert set(response.unmatched) == {"朋友", "未知词"}
    assert "999999" in response.warnings[0]

    stored = session.get(PracticeEvaluation, response.evaluation_id)
    assert stored is not None
    assert stored.mode == "recognition"
    assert stored.structure_score == 1
    word_rows = list(
        session.scalars(
            select(PracticeWordScore).where(
                PracticeWordScore.evaluation_id == response.evaluation_id
            )
        )
    )
    assert len(word_rows) == 4
    by_surface = {row.surface: row for row in word_rows}
    assert by_surface["比赛"].known is True
    assert by_surface["参加"].known is True
    assert by_surface["朋友"].known is False
    assert by_surface["未知词"].word_id is None
    structure_rows = list(
        session.scalars(
            select(PracticeStructureScore).where(
                PracticeStructureScore.evaluation_id == response.evaluation_id
            )
        )
    )
    assert len(structure_rows) == 1
    assert structure_rows[0].grammar_point_id == grammar_id
    assert structure_rows[0].score == 1


def test_record_practice_evaluation_production_mode(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _sync_sample(session, settings, sample_notes, sample_cards)

    response = PracticeService(session).record(
        RecordPracticeEvaluationRequest(
            mode="production",
            source_text="Mein Freund nimmt am Wettkampf teil.",
            user_response="我的朋友参加比赛。",
            word_scores=[
                WordScoreInput(word="参加", score=1),
                WordScoreInput(word="比赛", score=0),
            ],
            structure_score=0,
        )
    )
    session.commit()

    assert response.unmatched == []
    assert any("without grammar_point_ids" in warning for warning in response.warnings)
    stored = session.get(PracticeEvaluation, response.evaluation_id)
    assert stored is not None
    assert stored.mode == "production"
    word_rows = list(
        session.scalars(
            select(PracticeWordScore).where(
                PracticeWordScore.evaluation_id == response.evaluation_id
            )
        )
    )
    assert len(word_rows) == 2
    assert {row.score for row in word_rows} == {0, 1}


def test_record_practice_evaluation_rejects_invalid_scores() -> None:
    with pytest.raises(ValidationError):
        WordScoreInput(word="比赛", score=3)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        RecordPracticeEvaluationRequest(
            mode="recognition",
            source_text="x",
            user_response="y",
            word_scores=[],
        )
