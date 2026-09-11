"""Chinese script selection and conversion."""

from __future__ import annotations

from typing import Literal

from opencc import OpenCC

from sprachapp_mcp.db.models import Word

ChineseScript = Literal["simplified", "traditional"]

_TO_SIMPLIFIED = OpenCC("t2s")
_TO_TRADITIONAL = OpenCC("s2t")


def to_simplified(value: str) -> str:
    """Convert Chinese text to Simplified Chinese."""
    return _TO_SIMPLIFIED.convert(value)


def render_word(word: Word, script: ChineseScript) -> str:
    """Render a stored word in the requested Chinese script."""
    if script == "traditional":
        return word.traditional or _TO_TRADITIONAL.convert(word.simplified)
    return _TO_SIMPLIFIED.convert(word.simplified)
