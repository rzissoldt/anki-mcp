"""Tests for HSK grammar parsing, import, and structure sampling."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.errors import GrammarUnavailableError
from sprachapp_mcp.grammar.contracts import (
    ListStructuresRequest,
    SampleSentenceStructureRequest,
)
from sprachapp_mcp.grammar.hints import GrammarHintsOverlay
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.grammar.parser import (
    GrammarParser,
    build_pattern,
    classify_kind,
    normalize_text,
)
from sprachapp_mcp.grammar.service import GrammarService

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def test_classify_kind_and_pattern() -> None:
    assert classify_kind("句子的类型", "特殊句型", "把字句", "主语+把+宾语") == "structure"
    assert classify_kind("词类", "副词", "程度副词", "很") == "lexical"
    assert classify_kind("句子成分", "补语", "程度补语", "动词+得") == "component"
    assert classify_kind("句子的类型", "句类", "陈述句", "") == "other"
    assert classify_kind("句子的类型", "复句", "不用关联词语的复句", "") == "other"
    assert normalize_text("其 他") == "其他"
    assert build_pattern("其 他", "看起来") == "其他: 看起来"
    assert build_pattern("进行态", "（1）……在/正在+动词") == "进行态: ……在/正在+动词"


def test_parser_reads_fixture_levels() -> None:
    accepted, rejected = GrammarParser().parse_directory(FIXTURES)
    assert rejected == []
    assert {row.hsk_level for row in accepted} == {1, 4}
    structures = [row for row in accepted if row.kind == "structure"]
    assert len(structures) >= 5
    assert any(row.pattern.startswith("主语+把") or "把" in row.pattern for row in structures)
    assert any(row.detail == "其他" and row.pattern == "其他: 看起来" for row in structures)
    assert all(
        not (row.detail == "不用关联词语的复句" and row.kind == "structure") for row in accepted
    )


def test_import_and_sample_respects_max_hsk(session: Session) -> None:
    result = GrammarImporter(session).import_directory(FIXTURES)
    assert result.unchanged is False
    assert result.rows_imported >= 8
    session.commit()

    points = list(session.scalars(select(GrammarPoint)).all())
    assert any(point.hsk_level == 1 for point in points)
    assert any(point.hsk_level == 4 for point in points)

    service = GrammarService(session)
    low = service.sample(SampleSentenceStructureRequest(max_hsk_level=1, count=3, seed=1))
    assert low.structures
    assert all(item.hsk_level <= 1 for item in low.structures)

    high = service.sample(SampleSentenceStructureRequest(max_hsk_level=4, count=3, seed=2))
    assert len(high.structures) == 3
    assert all(item.hsk_level <= 4 for item in high.structures)

    again = GrammarImporter(session).import_directory(FIXTURES)
    assert again.unchanged is True


def test_sample_raises_when_empty(session: Session) -> None:
    with pytest.raises(GrammarUnavailableError):
        GrammarService(session).sample(
            SampleSentenceStructureRequest(max_hsk_level=2, count=1)
        )


def test_list_structures_filters_kind_and_level(session: Session) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()

    service = GrammarService(session, hints=GrammarHintsOverlay.empty())
    all_structures = service.list_structures(ListStructuresRequest())
    assert all_structures.structures
    assert all(
        item.band_label and item.pattern and item.category and item.detail is not None
        for item in all_structures.structures
    )
    assert set(all_structures.structures[0].model_dump()) == {
        "id",
        "hsk_level",
        "band_label",
        "pattern",
        "category",
        "subcategory",
        "detail",
        "hint_de",
        "category_de",
        "subcategory_de",
        "role",
        "family",
    }
    # Fixture catalog has no German overlay next to it → hints stay null.
    assert all(item.hint_de is None for item in all_structures.structures)
    assert all(item.category_de is None for item in all_structures.structures)
    assert all(item.hsk_level in {1, 4} for item in all_structures.structures)
    # Lexical / empty-label rows must not appear.
    points = list(session.scalars(select(GrammarPoint)).all())
    structure_ids = {p.id for p in points if p.kind == "structure"}
    listed_ids = {item.id for item in all_structures.structures}
    assert listed_ids == structure_ids

    low = service.list_structures(ListStructuresRequest(max_hsk_level=1))
    assert low.structures
    assert all(item.hsk_level <= 1 for item in low.structures)
    assert all(item.band_label == "1" for item in low.structures)
    levels = [item.hsk_level for item in all_structures.structures]
    assert levels == sorted(levels)


def test_sample_ids_allowlist(session: Session) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()

    structures = list(
        session.scalars(select(GrammarPoint).where(GrammarPoint.kind == "structure")).all()
    )
    assert len(structures) >= 2
    chosen = structures[0]
    other_level = next(p for p in structures if p.hsk_level != chosen.hsk_level)
    lexical = session.scalars(
        select(GrammarPoint).where(GrammarPoint.kind == "lexical")
    ).first()
    assert lexical is not None

    service = GrammarService(session)
    response = service.sample(
        SampleSentenceStructureRequest(
            max_hsk_level=4,
            count=1,
            seed=1,
            ids=[chosen.id, 999_999, lexical.id],
        )
    )
    assert len(response.structures) == 1
    assert response.structures[0].id == chosen.id
    assert any("999999" in warning for warning in response.warnings)
    assert any(str(lexical.id) in warning for warning in response.warnings)

    capped = service.sample(
        SampleSentenceStructureRequest(
            max_hsk_level=min(chosen.hsk_level, other_level.hsk_level),
            count=2,
            seed=1,
            ids=[chosen.id, other_level.id],
        )
    )
    assert all(
        item.hsk_level <= min(chosen.hsk_level, other_level.hsk_level)
        for item in capped.structures
    )
    assert not any("Unknown grammar_point_ids" in warning for warning in capped.warnings)

    with pytest.raises(GrammarUnavailableError):
        service.sample(
            SampleSentenceStructureRequest(max_hsk_level=4, count=1, ids=[999_999])
        )
