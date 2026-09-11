"""Transactional HSK grammar catalog import."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import GrammarImportRun, GrammarPoint
from sprachapp_mcp.errors import GrammarImportError
from sprachapp_mcp.grammar.parser import GrammarParser, ParsedGrammarRow


@dataclass(slots=True)
class GrammarImportResult:
    source_path: str
    source_sha256: str
    files_read: int
    rows_read: int
    rows_imported: int
    rows_rejected: int
    rows_removed: int
    import_run_id: int | None
    unchanged: bool = False
    rejected_examples: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def directory_sha256(directory: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(directory.glob("HSK *.json"))
    if not files:
        raise GrammarImportError(f"No HSK *.json grammar files found in {directory}")
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(path.read_bytes())
        except OSError as exc:
            raise GrammarImportError(f"Could not read grammar source: {path}") from exc
        digest.update(b"\0")
    return digest.hexdigest()


class GrammarImporter:
    """Import vendored HSK grammar JSON into SQLite."""

    def __init__(self, session: Session, parser: GrammarParser | None = None) -> None:
        self.session = session
        self.parser = parser or GrammarParser()

    def import_directory(
        self,
        source: str | Path,
        *,
        force: bool = False,
    ) -> GrammarImportResult:
        directory = Path(source).expanduser().resolve()
        if not directory.is_dir():
            raise GrammarImportError(f"HSK grammar directory not found: {directory}")

        started_at = datetime.now(UTC)
        source_sha = directory_sha256(directory)
        existing_run = self.session.scalar(
            select(GrammarImportRun)
            .where(
                GrammarImportRun.source_sha256 == source_sha,
                GrammarImportRun.success.is_(True),
            )
            .order_by(GrammarImportRun.id.desc())
        )
        point_count = int(self.session.scalar(select(func.count(GrammarPoint.id))) or 0)
        if not force and existing_run is not None and point_count > 0:
            return GrammarImportResult(
                source_path=str(directory),
                source_sha256=source_sha,
                files_read=existing_run.files_read,
                rows_read=existing_run.rows_read,
                rows_imported=existing_run.rows_imported,
                rows_rejected=existing_run.rows_rejected,
                rows_removed=0,
                import_run_id=existing_run.id,
                unchanged=True,
            )

        run = GrammarImportRun(
            source_path=str(directory),
            source_sha256=source_sha,
            started_at=started_at,
            success=False,
            files_read=0,
            rows_read=0,
            rows_imported=0,
            rows_rejected=0,
            rows_removed=0,
        )
        self.session.add(run)
        self.session.flush()

        try:
            accepted, rejected = self.parser.parse_directory(directory)
            source_files = {row.source_file for row in accepted}
            source_files |= {row.source_file for row in rejected}
            files_read = len(source_files)
            removed = self.session.scalar(select(func.count(GrammarPoint.id))) or 0
            self.session.execute(delete(GrammarPoint))
            for row in accepted:
                self.session.add(self._to_model(row, source_sha))
            self.session.flush()

            run.finished_at = datetime.now(UTC)
            run.success = True
            run.files_read = files_read
            run.rows_read = len(accepted) + len(rejected)
            run.rows_imported = len(accepted)
            run.rows_rejected = len(rejected)
            run.rows_removed = int(removed)
            self.session.flush()

            return GrammarImportResult(
                source_path=str(directory),
                source_sha256=source_sha,
                files_read=files_read,
                rows_read=len(accepted) + len(rejected),
                rows_imported=len(accepted),
                rows_rejected=len(rejected),
                rows_removed=int(removed),
                import_run_id=run.id,
                rejected_examples=[
                    {
                        "source_file": item.source_file,
                        "reason": item.reason,
                        "raw": item.raw,
                    }
                    for item in rejected[:10]
                ],
            )
        except Exception as exc:
            run.finished_at = datetime.now(UTC)
            run.success = False
            run.error_message = str(exc)
            self.session.flush()
            if isinstance(exc, GrammarImportError):
                raise
            raise GrammarImportError(f"HSK grammar import failed: {exc}") from exc

    @staticmethod
    def _to_model(row: ParsedGrammarRow, source_sha: str) -> GrammarPoint:
        return GrammarPoint(
            hsk_level=row.hsk_level,
            band_label=row.band_label,
            category=row.category,
            subcategory=row.subcategory,
            detail=row.detail,
            content=row.content,
            pattern=row.pattern,
            kind=row.kind,
            source=row.source,
            source_sha256=source_sha,
        )
