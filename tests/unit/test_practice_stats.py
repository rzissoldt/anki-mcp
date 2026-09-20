"""Tests for practice evaluation aggregation and normalization."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.practice.contracts import (
    RecordPracticeEvaluationRequest,
    StructureStatsRequest,
    VocabularyStatsRequest,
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


def _seed_evaluations(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> int:
    _sync_sample(session, settings, sample_notes, sample_cards)
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()
    grammar_id = session.scalars(select(GrammarPoint.id)).first()
    assert grammar_id is not None
    service = PracticeService(session)

    service.record(
        RecordPracticeEvaluationRequest(
            mode="recognition",
            source_text="我的朋友参加了一个比赛。",
            user_response="Mein Freund hat an einem Wettkampf teilgenommen.",
            word_scores=[
                WordScoreInput(word="参加", score=2),
                WordScoreInput(word="比赛", score=1),
                WordScoreInput(word="未知词", score=0),
            ],
            structure_score=2,
            grammar_point_ids=[grammar_id],
        )
    )
    service.record(
        RecordPracticeEvaluationRequest(
            mode="production",
            source_text="Mein Freund nimmt am Wettkampf teil.",
            user_response="我的朋友参加比赛。",
            word_scores=[
                WordScoreInput(word="参加", score=1),
                WordScoreInput(word="比赛", score=0),
            ],
            structure_score=1,
            grammar_point_ids=[grammar_id],
        )
    )
    service.record(
        RecordPracticeEvaluationRequest(
            mode="recognition",
            source_text="又一次比赛。",
            user_response="Noch ein Wettkampf.",
            word_scores=[
                WordScoreInput(word="比赛", score=2),
            ],
            structure_score=2,
            grammar_point_ids=[grammar_id],
        )
    )
    session.commit()
    return grammar_id


def test_practice_overview_and_structure_normalization(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    grammar_id = _seed_evaluations(session, settings, sample_notes, sample_cards)
    service = PracticeService(session)

    overview = service.overview()
    assert overview.total_evaluations == 3
    assert overview.structures_scored_distinct == 1
    assert overview.words_scored_distinct >= 3
    assert overview.last_evaluation_at is not None

    # Scores 2+1+2 over 3 evaluations → 5 / 6 ≈ 0.833
    structures = service.structure_stats(StructureStatsRequest()).structures
    assert len(structures) == 1
    item = structures[0]
    assert item.grammar_point_id == grammar_id
    assert item.evaluation_count == 3
    assert item.total_points == 5
    assert abs(item.normalized_score - (5 / 6)) < 1e-9


def test_structure_stats_filters_by_mode_and_min_evaluations(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _seed_evaluations(session, settings, sample_notes, sample_cards)
    service = PracticeService(session)

    recognition = service.structure_stats(
        StructureStatsRequest(mode="recognition")
    ).structures
    assert len(recognition) == 1
    assert recognition[0].evaluation_count == 2
    assert recognition[0].total_points == 4
    assert abs(recognition[0].normalized_score - 1.0) < 1e-9

    filtered = service.structure_stats(
        StructureStatsRequest(min_evaluations=4)
    ).structures
    assert filtered == []


def test_vocabulary_stats_normalization_and_only_known(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _seed_evaluations(session, settings, sample_notes, sample_cards)
    service = PracticeService(session)

    words = service.vocabulary_stats(VocabularyStatsRequest()).words
    by_word = {item.word: item for item in words}
    assert "参加" in by_word
    assert "比赛" in by_word
    assert "未知词" in by_word

    # 参加: scores 2+1 → 3 / 4 = 0.75
    assert by_word["参加"].evaluation_count == 2
    assert by_word["参加"].total_points == 3
    assert abs(by_word["参加"].normalized_score - 0.75) < 1e-9
    assert by_word["参加"].known is True

    # 比赛: scores 1+0+2 → 3 / 6 = 0.5
    assert by_word["比赛"].evaluation_count == 3
    assert by_word["比赛"].total_points == 3
    assert abs(by_word["比赛"].normalized_score - 0.5) < 1e-9

    assert by_word["未知词"].word_id is None
    assert by_word["未知词"].known is False

    known_only = service.vocabulary_stats(
        VocabularyStatsRequest(only_known=True)
    ).words
    assert all(item.known for item in known_only)
    assert "未知词" not in {item.word for item in known_only}

    weakest_first = service.vocabulary_stats(
        VocabularyStatsRequest(sort="normalized_score", order="asc")
    ).words
    scores = [item.normalized_score for item in weakest_first]
    assert scores == sorted(scores)
