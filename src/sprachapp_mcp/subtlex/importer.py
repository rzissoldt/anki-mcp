"""Transactional SUBTLEX-CH import service."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.db.models import SubtlexEntry, SubtlexImportRun, Word
from sprachapp_mcp.errors import SubtlexImportError
from sprachapp_mcp.subtlex.parser import (
    ParsedSubtlexRow,
    RejectedSubtlexRow,
    SubtlexParser,
)


@dataclass(slots=True)
class SubtlexImportResult:
    source_path: str
    source_sha256: str
    rows_read: int
    rows_imported: int
    rows_rejected: int
    words_created: int
    entries_removed: int
    import_run_id: int | None
    unchanged: bool = False
    rejected_examples: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
    except OSError as exc:
        raise SubtlexImportError(f"Could not read SUBTLEX source: {path}") from exc
    return digest.hexdigest()


class SubtlexImporter:
    """Import the combined SUBTLEX-CH file into canonical word records."""

    def __init__(self, session: Session, parser: SubtlexParser | None = None) -> None:
        self.session = session
        self.parser = parser or SubtlexParser()

    def import_file(self, source: str | Path) -> SubtlexImportResult:
        path = Path(source).expanduser().resolve()
        source_hash = file_sha256(path)
        unchanged = self._unchanged_result(path, source_hash)
        if unchanged is not None:
            return unchanged

        rows: dict[str, ParsedSubtlexRow] = {}
        rows_read = 0
        rows_rejected = 0
        rejected_examples: list[dict[str, Any]] = []
        for item in self.parser.iter_rows(path):
            rows_read += 1
            if isinstance(item, RejectedSubtlexRow):
                rows_rejected += 1
                if len(rejected_examples) < 20:
                    rejected_examples.append(
                        {"source_row": item.source_row, "reason": item.reason}
                    )
                continue
            normalized = normalize_chinese(item.word)
            if not normalized:
                rows_rejected += 1
                continue
            previous = rows.get(normalized)
            if previous is not None:
                rows_rejected += 1
                if len(rejected_examples) < 20:
                    rejected_examples.append(
                        {
                            "source_row": item.source_row,
                            "reason": (
                                f"duplicate normalized word {normalized!r}; "
                                "kept the row with the highest count"
                            ),
                        }
                    )
                if item.word_count <= previous.word_count:
                    continue
            rows[normalized] = item

        if not rows:
            raise SubtlexImportError("SUBTLEX source contains no valid data rows.")

        run = SubtlexImportRun(
            source_path=str(path),
            source_sha256=source_hash,
            started_at=datetime.now(UTC),
            success=False,
            rows_read=rows_read,
            rows_imported=0,
            rows_rejected=rows_rejected,
            words_created=0,
        )
        self.session.add(run)
        self.session.flush()

        existing_words = {
            word.normalized: word for word in self.session.scalars(select(Word)).all()
        }
        missing = [
            {
                "simplified": row.word,
                "normalized": normalized,
                "pinyin": row.pinyin,
            }
            for normalized, row in rows.items()
            if normalized not in existing_words
        ]
        if missing:
            self.session.execute(insert(Word), missing)
            self.session.flush()
            existing_words = {
                word.normalized: word for word in self.session.scalars(select(Word)).all()
            }

        rank_by_word = self._frequency_ranks(rows)
        existing_entries = {
            entry.word_id: entry
            for entry in self.session.scalars(select(SubtlexEntry)).all()
        }
        imported_word_ids: set[int] = set()
        total = len(rows)
        now = datetime.now(UTC)

        for normalized, row in rows.items():
            word = existing_words[normalized]
            imported_word_ids.add(word.id)
            if row.pinyin and not word.pinyin:
                word.pinyin = row.pinyin
            rank = rank_by_word[normalized]
            percentile = 1.0 if total == 1 else (total - rank) / (total - 1)
            values: dict[str, Any] = {
                "word_count": row.word_count,
                "frequency_per_million": row.frequency_per_million,
                "log_frequency": row.log_frequency,
                "contextual_diversity": row.contextual_diversity,
                "contextual_diversity_percent": row.contextual_diversity_percent,
                "log_contextual_diversity": row.log_contextual_diversity,
                "frequency_rank": rank,
                "frequency_percentile": percentile,
                "dominant_pos": row.dominant_pos,
                "dominant_pos_count": row.dominant_pos_count,
                "dominant_pos_ratio": row.dominant_pos_ratio,
                "pos_counts_json": row.pos_counts,
                "pos_distribution_json": row.pos_distribution,
                "pinyin": row.pinyin,
                "translations_json": row.translations,
                "source_row": row.source_row,
                "updated_at": now,
            }
            entry = existing_entries.get(word.id)
            if entry is None:
                self.session.add(SubtlexEntry(word_id=word.id, **values))
            else:
                for field_name, value in values.items():
                    setattr(entry, field_name, value)

        removed = 0
        for word_id, entry in existing_entries.items():
            if word_id not in imported_word_ids:
                self.session.delete(entry)
                removed += 1

        run.finished_at = now
        run.success = True
        run.rows_imported = len(rows)
        run.words_created = len(missing)
        self.session.flush()
        return SubtlexImportResult(
            source_path=str(path),
            source_sha256=source_hash,
            rows_read=rows_read,
            rows_imported=len(rows),
            rows_rejected=rows_rejected,
            words_created=len(missing),
            entries_removed=removed,
            import_run_id=run.id,
            rejected_examples=rejected_examples,
        )

    def _unchanged_result(
        self,
        path: Path,
        source_hash: str,
    ) -> SubtlexImportResult | None:
        stmt = (
            select(SubtlexImportRun)
            .where(
                SubtlexImportRun.source_sha256 == source_hash,
                SubtlexImportRun.success.is_(True),
            )
            .order_by(SubtlexImportRun.finished_at.desc())
            .limit(1)
        )
        previous = self.session.scalars(stmt).first()
        if previous is None:
            return None
        entry_count = int(self.session.scalar(select(func.count(SubtlexEntry.word_id))) or 0)
        if entry_count != previous.rows_imported:
            return None
        return SubtlexImportResult(
            source_path=str(path),
            source_sha256=source_hash,
            rows_read=previous.rows_read,
            rows_imported=previous.rows_imported,
            rows_rejected=previous.rows_rejected,
            words_created=0,
            entries_removed=0,
            import_run_id=previous.id,
            unchanged=True,
        )

    @staticmethod
    def _frequency_ranks(rows: dict[str, ParsedSubtlexRow]) -> dict[str, int]:
        ordered = sorted(
            rows.items(),
            key=lambda item: (-item[1].word_count, item[0]),
        )
        ranks: dict[str, int] = {}
        previous_count: int | None = None
        current_rank = 0
        for position, (normalized, row) in enumerate(ordered, start=1):
            if row.word_count != previous_count:
                current_rank = position
                previous_count = row.word_count
            ranks[normalized] = current_rank
        return ranks
