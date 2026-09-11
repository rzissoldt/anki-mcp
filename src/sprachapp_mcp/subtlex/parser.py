"""Parser for the combined UTF-8 SUBTLEX-CH word/POS file."""

from __future__ import annotations

import csv
import re
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import IO
from zipfile import BadZipFile, ZipFile

from sprachapp_mcp.errors import SubtlexImportError

_SEPARATOR_RE = re.compile(r"[\s,;|/.]+")
_TRANSLATION_SEPARATOR_RE = re.compile(r"\s*[;|]\s*")


def _header_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold().replace("%", "percent"))


_ALIASES: dict[str, tuple[str, ...]] = {
    "word": ("word", "wordform", "simplified", "chineseword"),
    "word_count": ("wcount", "wf", "wordcount", "frequency"),
    "frequency_per_million": ("wmillion", "wpermillion", "freqpermillion", "pmw"),
    "log_frequency": ("logw", "log10w", "logfrequency", "logfreq"),
    "contextual_diversity": ("wcd", "contextualdiversity", "cd"),
    "contextual_diversity_percent": (
        "wcdpercent",
        "wcdpct",
        "contextualdiversitypercent",
        "cdpercent",
    ),
    "log_contextual_diversity": (
        "logwcd",
        "log10cd",
        "logcontextualdiversity",
        "logcd",
    ),
    "dominant_pos": ("dominantpos", "dompos"),
    "dominant_pos_count": (
        "dominantposfreq",
        "dominantposfrequency",
        "dominantposcount",
        "domposfreq",
    ),
    "dominant_pos_ratio": (
        "dominantpospercentage",
        "dominantpospercent",
        "dominantposratio",
        "dompospercentage",
    ),
    "all_pos": ("allpos", "pos", "posroles"),
    "all_pos_counts": ("allposfreq", "allposfrequencies", "posfreq", "poscounts"),
    "pinyin": ("pinyin", "pinjin"),
    "translations": (
        "english",
        "translation",
        "translations",
        "englishtranslation",
        "englishtranslations",
        "engtran",
    ),
}


@dataclass(frozen=True, slots=True)
class ParsedSubtlexRow:
    source_row: int
    word: str
    word_count: int
    frequency_per_million: float
    log_frequency: float | None
    contextual_diversity: int | None
    contextual_diversity_percent: float | None
    log_contextual_diversity: float | None
    dominant_pos: str | None
    dominant_pos_count: int | None
    dominant_pos_ratio: float | None
    pos_counts: dict[str, int]
    pos_distribution: dict[str, float]
    pinyin: str | None
    translations: list[str]


@dataclass(frozen=True, slots=True)
class RejectedSubtlexRow:
    source_row: int
    reason: str


def _optional_float(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    cleaned = value.strip().replace("%", "")
    return float(cleaned)


def _optional_int(value: str | None) -> int | None:
    number = _optional_float(value)
    return None if number is None else int(number)


def _as_ratio(value: str | None) -> float | None:
    number = _optional_float(value)
    if number is None:
        return None
    return number / 100.0 if number > 1.0 else number


def _split_values(value: str | None) -> list[str]:
    if value is None:
        return []
    return [part for part in _SEPARATOR_RE.split(value.strip()) if part]


def _parse_pos(
    roles_value: str | None,
    counts_value: str | None,
    dominant_pos: str | None,
    dominant_count: int | None,
) -> tuple[dict[str, int], dict[str, float]]:
    roles = _split_values(roles_value)
    raw_counts = _split_values(counts_value)
    counts: dict[str, int] = {}
    if roles and len(roles) == len(raw_counts):
        try:
            counts = {
                role: int(float(count))
                for role, count in zip(roles, raw_counts, strict=True)
            }
        except ValueError:
            counts = {}
    if not counts and dominant_pos and dominant_count is not None:
        counts = {dominant_pos: dominant_count}
    total = sum(max(count, 0) for count in counts.values())
    distribution = (
        {role: max(count, 0) / total for role, count in counts.items()} if total else {}
    )
    return counts, distribution


@contextmanager
def open_subtlex_text(path: Path) -> Iterator[IO[str]]:
    """Open a plain UTF-8 file or the sole text-like member of a ZIP."""
    if not path.is_file():
        raise SubtlexImportError(f"SUBTLEX source does not exist: {path}")

    if path.suffix.casefold() != ".zip":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            yield handle
        return

    try:
        with ZipFile(path) as archive:
            candidates = [
                member
                for member in archive.infolist()
                if not member.is_dir()
                and Path(member.filename).suffix.casefold()
                in {"", ".txt", ".csv", ".tsv", ".utf8"}
            ]
            if len(candidates) != 1:
                names = ", ".join(member.filename for member in candidates) or "(none)"
                raise SubtlexImportError(
                    "Expected exactly one text-like file in the SUBTLEX ZIP; "
                    f"found {len(candidates)}: {names}"
                )
            import io

            with archive.open(candidates[0]) as binary:
                with io.TextIOWrapper(binary, encoding="utf-8-sig", newline="") as handle:
                    yield handle
    except BadZipFile as exc:
        raise SubtlexImportError(f"Invalid SUBTLEX ZIP file: {path}") from exc


class SubtlexParser:
    """Stream parsed or rejected rows from a combined SUBTLEX-CH file."""

    def iter_rows(
        self,
        path: Path,
    ) -> Iterator[ParsedSubtlexRow | RejectedSubtlexRow]:
        with open_subtlex_text(path) as handle:
            first_line = handle.readline()
            if not first_line:
                raise SubtlexImportError("SUBTLEX source is empty.")
            delimiter = "\t" if first_line.count("\t") >= first_line.count(",") else ","
            reader = csv.DictReader(chain([first_line], handle), delimiter=delimiter)
            if not reader.fieldnames:
                raise SubtlexImportError("SUBTLEX source has no header.")
            columns = self._resolve_columns(reader.fieldnames)

            for raw in reader:
                source_row = reader.line_num
                try:
                    yield self._parse_row(raw, columns, source_row)
                except (TypeError, ValueError) as exc:
                    yield RejectedSubtlexRow(source_row, str(exc))

    @staticmethod
    def _resolve_columns(fieldnames: Sequence[str]) -> dict[str, str]:
        available = {_header_key(name): name for name in fieldnames if name is not None}
        resolved: dict[str, str] = {}
        for canonical, aliases in _ALIASES.items():
            for alias in aliases:
                if alias in available:
                    resolved[canonical] = available[alias]
                    break
        missing = {
            name for name in ("word", "word_count", "frequency_per_million") if name not in resolved
        }
        if missing:
            rendered = ", ".join(sorted(missing))
            headers = ", ".join(fieldnames)
            raise SubtlexImportError(
                f"Combined SUBTLEX header is missing required columns: {rendered}. "
                f"Found: {headers}"
            )
        return resolved

    @staticmethod
    def _parse_row(
        raw: dict[str, str],
        columns: dict[str, str],
        source_row: int,
    ) -> ParsedSubtlexRow:
        def value(name: str) -> str | None:
            column = columns.get(name)
            return raw.get(column) if column else None

        word = (value("word") or "").strip()
        if not word:
            raise ValueError("word is empty")
        word_count = _optional_int(value("word_count"))
        frequency_per_million = _optional_float(value("frequency_per_million"))
        if word_count is None or word_count < 0:
            raise ValueError("word count must be a non-negative number")
        if frequency_per_million is None or frequency_per_million < 0:
            raise ValueError("frequency per million must be a non-negative number")

        dominant_pos = (value("dominant_pos") or "").strip() or None
        dominant_count = _optional_int(value("dominant_pos_count"))
        pos_counts, pos_distribution = _parse_pos(
            value("all_pos"),
            value("all_pos_counts"),
            dominant_pos,
            dominant_count,
        )
        dominant_ratio = _as_ratio(value("dominant_pos_ratio"))
        if dominant_ratio is None and dominant_count is not None and word_count > 0:
            dominant_ratio = dominant_count / word_count
        translation_value = value("translations") or ""
        translations = [
            item.strip()
            for item in _TRANSLATION_SEPARATOR_RE.split(translation_value)
            if item.strip()
        ]
        return ParsedSubtlexRow(
            source_row=source_row,
            word=word,
            word_count=word_count,
            frequency_per_million=frequency_per_million,
            log_frequency=_optional_float(value("log_frequency")),
            contextual_diversity=_optional_int(value("contextual_diversity")),
            contextual_diversity_percent=_optional_float(
                value("contextual_diversity_percent")
            ),
            log_contextual_diversity=_optional_float(value("log_contextual_diversity")),
            dominant_pos=dominant_pos,
            dominant_pos_count=dominant_count,
            dominant_pos_ratio=dominant_ratio,
            pos_counts=pos_counts,
            pos_distribution=pos_distribution,
            pinyin=(value("pinyin") or "").strip() or None,
            translations=translations,
        )
