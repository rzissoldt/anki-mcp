"""Tests for MCP tool registration, schemas, validation, and structured output."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import sprachapp_mcp.mcp.server as server_module
from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.mcp.server import mcp

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def test_mcp_registers_expected_tool_schemas() -> None:
    tools = asyncio.run(mcp.list_tools())
    by_name = {tool.name: tool for tool in tools}

    assert set(by_name) == {
        "sample_sentence_structure",
        "sample_vocabulary",
        "inspect_vocabulary",
        "find_related_vocabulary",
        "record_practice_evaluation",
    }
    assert set(by_name["sample_sentence_structure"].input_schema["properties"]) == {
        "max_hsk_level",
        "count",
        "seed",
        "categories",
    }
    assert by_name["sample_sentence_structure"].input_schema["required"] == ["max_hsk_level"]
    assert by_name["sample_sentence_structure"].input_schema["properties"]["count"]["default"] == 3
    assert set(by_name["sample_vocabulary"].input_schema["properties"]) == {
        "slots",
        "strategy",
        "min_familiarity",
        "max_familiarity",
        "seed",
        "script",
    }
    assert by_name["sample_vocabulary"].input_schema["required"] == ["slots"]
    assert by_name["sample_vocabulary"].input_schema["properties"]["script"]["default"] == (
        "simplified"
    )
    assert set(by_name["find_related_vocabulary"].input_schema["properties"]) == {
        "seed_words",
        "only_known",
        "only_seen",
        "strategy",
        "min_familiarity",
        "max_familiarity",
        "limit",
        "script",
    }
    assert (
        by_name["find_related_vocabulary"].input_schema["properties"]["only_seen"]["default"]
        is True
    )
    assert set(by_name["record_practice_evaluation"].input_schema["properties"]) == {
        "mode",
        "source_text",
        "user_response",
        "word_scores",
        "structure_score",
        "grammar_point_ids",
    }
    assert set(by_name["record_practice_evaluation"].input_schema["required"]) == {
        "mode",
        "source_text",
        "user_response",
        "word_scores",
    }
    assert "sample_sentence_structure" in (mcp.instructions or "")
    assert "record_practice_evaluation" in (mcp.instructions or "")
    assert "structuredContent" not in (mcp.instructions or "")


def test_mcp_rejects_invalid_sampling_input() -> None:
    with pytest.raises(Exception, match="Error executing tool sample_vocabulary"):
        asyncio.run(mcp.call_tool("sample_vocabulary", {"slots": []}))


def test_mcp_returns_structured_sentence_structures(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()
    monkeypatch.setattr(server_module, "_initialized", True)

    result = asyncio.run(
        mcp.call_tool(
            "sample_sentence_structure",
            {"max_hsk_level": 4, "count": 2, "seed": 7},
        )
    )

    assert result.is_error is False
    assert result.structured_content is None
    payload = json.loads(result.content[0].text)
    structures = payload["structures"]
    assert len(structures) == 2
    assert all(item["hsk_level"] <= 4 for item in structures)
    assert set(structures[0]) == {"id", "hsk_level", "pattern", "category"}
    assert "max_hsk_level" not in payload
    assert "count" not in payload


def test_mcp_returns_structured_inspection(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes[:1],
        cards=[card for card in sample_cards if card.note_id == 1],
    )
    assert AnkiSyncService(provider, session, settings).sync(mode="full").success
    session.commit()
    monkeypatch.setattr(server_module, "_initialized", True)

    result = asyncio.run(mcp.call_tool("inspect_vocabulary", {"words": ["比赛"]}))

    assert result.is_error is False
    assert result.structured_content is None
    assert len(result.content) == 1
    assert result.content[0].type == "text"
    inspected = json.loads(result.content[0].text)["words"][0]
    assert inspected["word"] == "比赛"
    assert inspected["found"] is True
    assert inspected["known"] is True
    assert set(inspected) == {
        "word",
        "found",
        "known",
        "meanings",
        "pos",
    }


def test_mcp_rejects_invalid_practice_evaluation_score() -> None:
    with pytest.raises(Exception, match="Error executing tool record_practice_evaluation"):
        asyncio.run(
            mcp.call_tool(
                "record_practice_evaluation",
                {
                    "mode": "recognition",
                    "source_text": "比赛",
                    "user_response": "Wettkampf",
                    "word_scores": [{"word": "比赛", "score": 3}],
                },
            )
        )


def test_mcp_records_practice_evaluation(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes[:1],
        cards=[card for card in sample_cards if card.note_id == 1],
    )
    assert AnkiSyncService(provider, session, settings).sync(mode="full").success
    session.commit()
    monkeypatch.setattr(server_module, "_initialized", True)

    result = asyncio.run(
        mcp.call_tool(
            "record_practice_evaluation",
            {
                "mode": "recognition",
                "source_text": "比赛",
                "user_response": "Wettkampf",
                "word_scores": [{"word": "比赛", "score": 2}],
                "structure_score": 2,
            },
        )
    )

    assert result.is_error is False
    assert result.structured_content is None
    payload = json.loads(result.content[0].text)
    assert payload["evaluation_id"] > 0
    assert set(payload) <= {"evaluation_id", "warnings", "unmatched"}
    assert any("without grammar_point_ids" in warning for warning in payload.get("warnings", []))
