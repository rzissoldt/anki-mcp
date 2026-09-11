"""Parse vendored HSK 3.0 syllabus grammar JSON into rule records."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from sprachapp_mcp.errors import GrammarImportError

GrammarKind = Literal["structure", "lexical", "component", "other"]

_LEVEL_FILE_RE = re.compile(r"^HSK\s+(?P<label>\d+(?:-\d+)?)\.json$", re.IGNORECASE)
_LEADING_ENUM_RE = re.compile(r"^（\d+）\s*")
# OCR often inserts spaces inside Chinese words, e.g. "其 他" → "其他".
_CJK_INTERNAL_SPACE_RE = re.compile(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])")
_SOURCE_NAME = "krmanik/HSK-3.0"


@dataclass(frozen=True, slots=True)
class ParsedGrammarRow:
    hsk_level: int
    band_label: str
    category: str
    subcategory: str
    detail: str
    content: str
    pattern: str
    kind: GrammarKind
    source: str
    source_file: str


@dataclass(frozen=True, slots=True)
class RejectedGrammarRow:
    source_file: str
    reason: str
    raw: dict[str, Any]


def normalize_text(value: str) -> str:
    """Strip edges and remove OCR spaces between adjacent CJK characters."""
    return _CJK_INTERNAL_SPACE_RE.sub("", value.strip())


def classify_kind(category: str, subcategory: str, detail: str, content: str) -> GrammarKind:
    """Classify a syllabus row into sampling-relevant kinds."""
    if not content.strip() and not detail.strip():
        return "other"
    if category in {"词类", "语素"}:
        return "lexical"
    if category == "句子成分":
        return "component"
    if category == "短语" and subcategory in {"结构类型", "功能类型"}:
        return "component"
    if category == "短语" and subcategory == "固定短语":
        return "structure" if content.strip() else "other"
    if category in {"句子的类型", "固定格式", "动作的态", "语段（句群）"}:
        # Labels without a concrete rule text are not usable structures.
        return "structure" if content.strip() else "other"
    if category == "特殊表达法":
        return "structure" if content.strip() else "other"
    return "other"


def build_pattern(detail: str, content: str) -> str:
    """Build a compact rule string from detail + content."""
    cleaned_content = _LEADING_ENUM_RE.sub("", normalize_text(content))
    detail = normalize_text(detail)
    if detail and cleaned_content:
        if cleaned_content.startswith(detail) or detail in cleaned_content:
            return cleaned_content
        return f"{detail}: {cleaned_content}"
    return cleaned_content or detail


def parse_level_from_filename(filename: str) -> tuple[int, str]:
    match = _LEVEL_FILE_RE.match(filename)
    if match is None:
        raise GrammarImportError(f"Unrecognized HSK grammar filename: {filename}")
    label = match.group("label")
    if "-" in label:
        start = int(label.split("-", 1)[0])
        return start, label
    level = int(label)
    return level, label


class GrammarParser:
    """Parse one or more HSK grammar JSON files."""

    def parse_directory(
        self,
        directory: Path,
    ) -> tuple[list[ParsedGrammarRow], list[RejectedGrammarRow]]:
        if not directory.is_dir():
            raise GrammarImportError(f"HSK grammar directory not found: {directory}")
        files = sorted(directory.glob("HSK *.json"))
        if not files:
            raise GrammarImportError(f"No HSK *.json grammar files found in {directory}")
        accepted: list[ParsedGrammarRow] = []
        rejected: list[RejectedGrammarRow] = []
        for path in files:
            file_accepted, file_rejected = self.parse_file(path)
            accepted.extend(file_accepted)
            rejected.extend(file_rejected)
        return accepted, rejected

    def parse_file(
        self,
        path: Path,
    ) -> tuple[list[ParsedGrammarRow], list[RejectedGrammarRow]]:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise GrammarImportError(f"Could not read grammar file: {path}") from exc
        except json.JSONDecodeError as exc:
            raise GrammarImportError(f"Invalid grammar JSON: {path}") from exc
        if not isinstance(raw, list):
            raise GrammarImportError(f"Grammar JSON must be a list: {path}")

        hsk_level, band_label = parse_level_from_filename(path.name)
        accepted: list[ParsedGrammarRow] = []
        rejected: list[RejectedGrammarRow] = []
        for item in raw:
            if not isinstance(item, dict):
                rejected.append(
                    RejectedGrammarRow(
                        source_file=path.name,
                        reason="row_not_object",
                        raw={"value": item},
                    )
                )
                continue
            category = normalize_text(str(item.get("类别") or ""))
            subcategory = normalize_text(str(item.get("类别名称") or ""))
            detail = normalize_text(str(item.get("细目") or ""))
            content = normalize_text(str(item.get("语法内容") or ""))
            if not category:
                rejected.append(
                    RejectedGrammarRow(
                        source_file=path.name,
                        reason="missing_category",
                        raw=item,
                    )
                )
                continue
            if not detail and not content:
                rejected.append(
                    RejectedGrammarRow(
                        source_file=path.name,
                        reason="empty_rule",
                        raw=item,
                    )
                )
                continue
            kind = classify_kind(category, subcategory, detail, content)
            accepted.append(
                ParsedGrammarRow(
                    hsk_level=hsk_level,
                    band_label=band_label,
                    category=category,
                    subcategory=subcategory,
                    detail=detail,
                    content=content,
                    pattern=build_pattern(detail, content),
                    kind=kind,
                    source=_SOURCE_NAME,
                    source_file=path.name,
                )
            )
        return accepted, rejected
