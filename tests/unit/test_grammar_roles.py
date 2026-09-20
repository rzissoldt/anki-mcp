"""Tests for pedagogical role/family overlays."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.orm import Session

from sprachapp_mcp.grammar.classify_roles import classify_row_heuristic
from sprachapp_mcp.grammar.contracts import (
    ListStructuresRequest,
    SampleFocusRequest,
    SampleFrameRequest,
)
from sprachapp_mcp.grammar.importer import GrammarImporter
from sprachapp_mcp.grammar.parser import GrammarParser
from sprachapp_mcp.grammar.roles import STRUCTURE_FAMILIES, GrammarRolesOverlay
from sprachapp_mcp.grammar.service import GrammarService

REPO_GRAMMAR_DIR = Path(__file__).resolve().parents[2] / "data" / "hsk_grammar"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def test_production_roles_overlay_covers_every_structure() -> None:
    accepted, _rejected = GrammarParser().parse_directory(REPO_GRAMMAR_DIR)
    structures = [row for row in accepted if row.kind == "structure"]
    assert len(structures) == 354

    overlay = GrammarRolesOverlay.load(REPO_GRAMMAR_DIR)
    assert overlay.role_count == 354

    missing: list[str] = []
    bad_family: list[str] = []
    core = 0
    for row in structures:
        labels = overlay.labels_for(
            hsk_level=row.hsk_level,
            category=row.category,
            subcategory=row.subcategory,
            detail=row.detail,
            content=row.content,
        )
        if labels.role is None or labels.family is None:
            missing.append(row.pattern)
            continue
        if labels.family not in STRUCTURE_FAMILIES:
            bad_family.append(f"{row.pattern}:{labels.family}")
        if labels.role == "core":
            core += 1
        # Hard category rules
        if row.category == "固定格式":
            assert labels.role == "focus"
            assert labels.family == "fixed_pattern"
        if row.category == "短语":
            assert labels.role == "focus"
            assert labels.family == "fixed_phrase"

    assert missing == []
    assert bad_family == []
    assert 40 <= core <= 70


def test_fixture_roles_overlay_and_sampling(session: Session) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()

    roles = GrammarRolesOverlay.load(FIXTURES)
    assert roles.role_count >= 5
    service = GrammarService(session, roles=roles)

    listed = service.list_structures(ListStructuresRequest())
    assert all(item.role in {"core", "focus"} for item in listed.structures)
    assert all(item.family in STRUCTURE_FAMILIES for item in listed.structures)

    frames = service.sample_frame(SampleFrameRequest(max_hsk_level=4, count=2, seed=1))
    assert frames.structures
    assert all(item.role == "core" for item in frames.structures)

    focus = service.sample_focus(SampleFocusRequest(max_hsk_level=4, count=1, seed=2))
    assert len(focus.structures) == 1
    assert focus.structures[0].role == "focus"


def test_heuristic_hard_rules() -> None:
    accepted, _ = GrammarParser().parse_directory(FIXTURES)
    structures = [row for row in accepted if row.kind == "structure"]
    phrase = next(r for r in structures if r.category == "短语")
    role, family = classify_row_heuristic(phrase)
    assert role == "focus"
    assert family == "fixed_phrase"
