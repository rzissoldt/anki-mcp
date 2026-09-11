"""Tests for SUBTLEX parsing, import, ranking, and lookup."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import SubtlexEntry, SubtlexImportRun
from sprachapp_mcp.db.repository import AnkiRepository
from sprachapp_mcp.errors import SubtlexImportError
from sprachapp_mcp.subtlex.importer import SubtlexImporter
from sprachapp_mcp.subtlex.parser import (
    ParsedSubtlexRow,
    RejectedSubtlexRow,
    SubtlexParser,
)
from sprachapp_mcp.subtlex.service import SubtlexService

FIXTURE = Path(__file__).parents[1] / "fixtures" / "subtlex_combined_sample.txt"


def test_parser_reads_combined_utf8_and_normalizes_pos() -> None:
    results = list(SubtlexParser().iter_rows(FIXTURE))
    parsed = [row for row in results if isinstance(row, ParsedSubtlexRow)]
    rejected = [row for row in results if isinstance(row, RejectedSubtlexRow)]

    assert len(parsed) == 3
    assert len(rejected) == 1
    assert parsed[0].word == "参加"
    assert parsed[0].pos_counts == {"v": 270, "n": 30}
    assert parsed[0].pos_distribution["v"] == pytest.approx(0.9)
    assert parsed[0].dominant_pos_ratio == pytest.approx(0.9)
    assert parsed[0].contextual_diversity == 200
    assert parsed[0].contextual_diversity_percent == pytest.approx(75.5)
    assert parsed[0].translations == ["participate", "join"]


def test_import_matches_existing_word_and_is_idempotent(session: Session) -> None:
    existing, created = AnkiRepository(session).get_or_create_word("比赛")
    session.flush()
    assert created

    first = SubtlexImporter(session).import_file(FIXTURE)
    session.commit()
    assert first.rows_read == 4
    assert first.rows_imported == 3
    assert first.rows_rejected == 1
    assert first.words_created == 2
    assert session.get(SubtlexEntry, existing.id) is not None

    second = SubtlexImporter(session).import_file(FIXTURE)
    assert second.unchanged is True
    assert second.import_run_id == first.import_run_id
    assert session.scalar(select(func.count(SubtlexEntry.word_id))) == 3
    assert session.scalar(select(func.count(SubtlexImportRun.id))) == 1


def test_rank_percentile_ties_and_lookup(session: Session) -> None:
    SubtlexImporter(session).import_file(FIXTURE)
    lookup = SubtlexService(session).inspect("  比赛 ")
    top = SubtlexService(session).inspect("参加")
    tied = SubtlexService(session).inspect("朋友")

    assert lookup is not None
    assert top is not None
    assert tied is not None
    assert top.frequency_rank == 1
    assert top.frequency_percentile == pytest.approx(1.0)
    assert lookup.frequency_rank == tied.frequency_rank == 2
    assert lookup.frequency_percentile == pytest.approx(0.5)
    assert lookup.pos_distribution == {"n": 0.7, "v": 0.3}
    assert SubtlexService(session).inspect("不存在") is None


def test_parser_accepts_zip(session: Session, tmp_path: Path) -> None:
    archive_path = tmp_path / "subtlex.zip"
    with ZipFile(archive_path, "w") as archive:
        archive.write(FIXTURE, arcname="SUBTLEX_CH_131210_CE.utf8")

    result = SubtlexImporter(session).import_file(archive_path)
    assert result.rows_imported == 3


def test_invalid_header_does_not_partially_import(session: Session, tmp_path: Path) -> None:
    invalid = tmp_path / "invalid.tsv"
    invalid.write_text("Word\tSomething\n比赛\t1\n", encoding="utf-8")

    with pytest.raises(SubtlexImportError, match="missing required columns"):
        SubtlexImporter(session).import_file(invalid)

    assert session.scalar(select(func.count(SubtlexEntry.word_id))) == 0
    assert session.scalar(select(func.count(SubtlexImportRun.id))) == 0


def test_reimport_replaces_stale_subtlex_entries(session: Session, tmp_path: Path) -> None:
    SubtlexImporter(session).import_file(FIXTURE)
    replacement = tmp_path / "replacement.tsv"
    replacement.write_text(
        "Word\tWCount\tW/million\tDominant.PoS\n比赛\t10\t0.3\tn\n",
        encoding="utf-8",
    )

    result = SubtlexImporter(session).import_file(replacement)
    assert result.rows_imported == 1
    assert result.entries_removed == 2
    assert session.scalar(select(func.count(SubtlexEntry.word_id))) == 1
