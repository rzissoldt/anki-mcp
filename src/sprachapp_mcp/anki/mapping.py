"""Configurable Anki note field mapping and normalization."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass

from sprachapp_mcp.anki.provider import AnkiNoteInfo
from sprachapp_mcp.config import Settings, get_settings
from sprachapp_mcp.errors import MappingError

_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(slots=True)
class MappedNoteFields:
    chinese: str
    meaning: str | None
    pinyin: str | None
    source_fields: dict[str, str]


def strip_html(value: str) -> str:
    """Remove HTML tags and unescape entities."""
    without_tags = _TAG_RE.sub(" ", value)
    unescaped = html.unescape(without_tags)
    return _WHITESPACE_RE.sub(" ", unescaped).strip()


def normalize_chinese(value: str) -> str:
    """Normalize Chinese expression for vocabulary keys."""
    cleaned = strip_html(value)
    # Remove zero-width and common separators while keeping CJK characters and letters
    cleaned = cleaned.replace("\u200b", "").replace("\ufeff", "")
    return cleaned.strip()


def first_matching_field(fields: dict[str, str], candidates: list[str]) -> tuple[str, str] | None:
    """Return (field_name, value) for the first non-empty matching candidate."""
    lowered = {name.lower(): (name, value) for name, value in fields.items()}
    for candidate in candidates:
        hit = lowered.get(candidate.lower())
        if hit is None:
            continue
        name, value = hit
        normalized = strip_html(value)
        if normalized:
            return name, normalized
    return None


class NoteFieldMapper:
    """Maps Anki note fields to chinese/meaning/pinyin using configured candidates."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def map_note(self, note: AnkiNoteInfo) -> MappedNoteFields:
        chinese_hit = first_matching_field(note.fields, self.settings.anki_field_chinese)
        if chinese_hit is None:
            raise MappingError(
                f"Note {note.note_id} has no Chinese field among "
                f"{self.settings.anki_field_chinese}."
            )

        chinese_field, chinese_raw = chinese_hit
        chinese = normalize_chinese(chinese_raw)
        if not chinese:
            raise MappingError(f"Note {note.note_id} Chinese field '{chinese_field}' is empty.")

        meaning_hit = first_matching_field(note.fields, self.settings.anki_field_meaning)
        pinyin_hit = first_matching_field(note.fields, self.settings.anki_field_pinyin)

        source_fields = {chinese_field: chinese}
        meaning = None
        pinyin = None
        if meaning_hit is not None:
            source_fields[meaning_hit[0]] = meaning_hit[1]
            meaning = meaning_hit[1]
        if pinyin_hit is not None:
            source_fields[pinyin_hit[0]] = pinyin_hit[1]
            pinyin = pinyin_hit[1]

        return MappedNoteFields(
            chinese=chinese,
            meaning=meaning,
            pinyin=pinyin,
            source_fields=source_fields,
        )
