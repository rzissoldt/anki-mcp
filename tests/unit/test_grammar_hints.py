"""Tests for German grammar hint overlays."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from sprachapp_mcp.grammar.contracts import ListStructuresRequest
from sprachapp_mcp.grammar.hints import GrammarHintsOverlay, identity_key
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.grammar.parser import GrammarParser
from sprachapp_mcp.grammar.service import GrammarService

REPO_GRAMMAR_DIR = Path(__file__).resolve().parents[2] / "data" / "hsk_grammar"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def test_production_overlay_covers_every_structure() -> None:
    accepted, _rejected = GrammarParser().parse_directory(REPO_GRAMMAR_DIR)
    structures = [row for row in accepted if row.kind == "structure"]
    assert len(structures) == 354

    overlay = GrammarHintsOverlay.load(REPO_GRAMMAR_DIR)
    assert overlay.hint_count == 354

    missing: list[str] = []
    for row in structures:
        labels = overlay.labels_for(
            hsk_level=row.hsk_level,
            category=row.category,
            subcategory=row.subcategory,
            detail=row.detail,
            content=row.content,
        )
        if not labels.hint_de:
            missing.append(row.pattern)
        assert labels.category_de, f"missing category_de for {row.category}"
        if row.subcategory:
            assert labels.subcategory_de, f"missing subcategory_de for {row.subcategory}"

    assert missing == []


def test_overlay_identity_is_not_db_id() -> None:
    a = identity_key(1, "句子的类型", "特殊句型", "“是”字句1", "表示等同或类属")
    b = identity_key(1, "句子的类型", "特殊句型", "“是”字句1", "表示等同或类属")
    assert a == b


def test_fixture_catalog_without_overlay_yields_null_hints(session: Session) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()

    empty = GrammarHintsOverlay.empty()
    service = GrammarService(session, hints=empty)
    listed = service.list_structures(ListStructuresRequest())
    assert listed.structures
    assert all(item.hint_de is None for item in listed.structures)
    assert all(item.category_de is None for item in listed.structures)


def test_list_structures_merges_production_hints(session: Session) -> None:
    assert GrammarImporter(session).import_directory(REPO_GRAMMAR_DIR).rows_imported > 0
    session.commit()

    overlay = GrammarHintsOverlay.load(REPO_GRAMMAR_DIR)
    service = GrammarService(session, hints=overlay)
    listed = service.list_structures(ListStructuresRequest(max_hsk_level=1))
    assert listed.structures
    assert all(item.hint_de for item in listed.structures)
    assert all(item.category_de for item in listed.structures)
    sample = next(item for item in listed.structures if "是" in item.pattern and "等同" in item.pattern)
    assert sample.hint_de is not None
    assert "ist" in sample.hint_de.lower() or "Zugehörigkeit" in sample.hint_de
    assert sample.category_de == "Satztypen"
