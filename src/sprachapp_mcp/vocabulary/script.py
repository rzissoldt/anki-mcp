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


def render_surface(
    simplified: str,
    traditional: str | None,
    script: ChineseScript,
) -> str:
    """Render a word surface in the requested Chinese script."""
    if script == "traditional":
        return traditional or _TO_TRADITIONAL.convert(simplified)
    return simplified


def render_word(word: Word, script: ChineseScript) -> str:
    """Render a stored word in the requested Chinese script."""
    return render_surface(word.simplified, word.traditional, script)
