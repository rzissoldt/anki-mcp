"""Tests for note field mapping."""

from __future__ import annotations

import pytest

from sprachapp_mcp.anki.mapping import NoteFieldMapper, normalize_chinese, strip_html
from sprachapp_mcp.anki.provider import AnkiNoteInfo
from sprachapp_mcp.config import Settings
from sprachapp_mcp.errors import MappingError


def test_strip_html_and_normalize() -> None:
    assert strip_html("<b>参加</b>") == "参加"
    assert normalize_chinese("  比&nbsp;赛  ") == "比 赛"


def test_map_note_success(settings: Settings) -> None:
    mapper = NoteFieldMapper(settings)
    note = AnkiNoteInfo(
        note_id=1,
        model_name="Chinese Vocabulary",
        deck_name="Chinese",
        tags=[],
        fields={"Hanzi": "苹果", "German": "Apfel", "Pinyin": "píngguǒ"},
    )
    mapped = mapper.map_note(note)
    assert mapped.chinese == "苹果"
    assert mapped.meaning == "Apfel"
    assert mapped.pinyin == "píngguǒ"


def test_map_note_missing_chinese(settings: Settings) -> None:
    mapper = NoteFieldMapper(settings)
    note = AnkiNoteInfo(
        note_id=2,
        model_name="Basic",
        deck_name="Chinese",
        tags=[],
        fields={"Question": "hello", "Answer": "world"},
    )
    with pytest.raises(MappingError):
        mapper.map_note(note)
