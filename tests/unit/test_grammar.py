"""Tests for HSK grammar parsing, import, and structure sampling."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.errors import GrammarUnavailableError
from sprachapp_mcp.grammar.contracts import SampleSentenceStructureRequest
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
