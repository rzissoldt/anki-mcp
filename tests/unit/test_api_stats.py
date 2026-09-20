"""HTTP smoke tests for the stats API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import sprachapp_mcp.api.app as api_app
from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.api.app import create_app
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.db.schema import create_all
from sprachapp_mcp.db.session import init_db
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.practice.contracts import (
    RecordPracticeEvaluationRequest,
    WordScoreInput,
)
from sprachapp_mcp.practice.service import PracticeService

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def _prepare_db(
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
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()
    grammar_id = session.scalars(select(GrammarPoint.id)).first()
    assert grammar_id is not None
    PracticeService(session).record(
        RecordPracticeEvaluationRequest(
            mode="recognition",
            source_text="我的朋友参加了一个比赛。",
            user_response="Mein Freund hat an einem Wettkampf teilgenommen.",
            word_scores=[
                WordScoreInput(word="参加", score=2),
                WordScoreInput(word="比赛", score=1),
            ],
            structure_score=2,
            grammar_point_ids=[grammar_id],
        )
    )
    session.commit()


def test_stats_api_endpoints(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _prepare_db(session, settings, sample_notes, sample_cards)
    session.close()

    # Re-bind factory to the same temp DB and force API lifespan init.
    init_db(settings)
    create_all(init_db(settings))
    api_app._initialized = False
    client = TestClient(create_app())

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    overview = client.get("/api/stats/overview")
    assert overview.status_code == 200
    payload = overview.json()
    assert payload["practice"]["total_evaluations"] == 1
    assert payload["practice"]["structures_scored_distinct"] == 1
    assert "notes_active" in payload
    assert "grammar_structures" in payload

    structures = client.get("/api/stats/structures")
    assert structures.status_code == 200
    structure_rows = structures.json()["structures"]
    assert len(structure_rows) == 1
    assert structure_rows[0]["evaluation_count"] == 1
    assert structure_rows[0]["total_points"] == 2
    assert structure_rows[0]["normalized_score"] == 1.0
    assert "pattern" in structure_rows[0]

    vocabulary = client.get("/api/stats/vocabulary?sort=normalized_score&order=asc")
    assert vocabulary.status_code == 200
    words = vocabulary.json()["words"]
    assert {row["word"] for row in words} >= {"参加", "比赛"}
    by_word = {row["word"]: row for row in words}
    assert by_word["参加"]["normalized_score"] == 1.0
    assert by_word["比赛"]["normalized_score"] == 0.5
