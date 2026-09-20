"""German UI overlays for HSK grammar structures (hints + category labels)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from sprachapp_mcp.config import get_settings

HINTS_FILENAME = "hints_de.json"
LABELS_FILENAME = "labels_de.json"

IdentityKey = tuple[int, str, str, str, str]


@dataclass(frozen=True, slots=True)
class GermanGrammarLabels:
    hint_de: str | None
    category_de: str | None
    subcategory_de: str | None


def identity_key(
    hsk_level: int,
    category: str,
    subcategory: str,
    detail: str,
    content: str,
) -> IdentityKey:
    """Same fields as ``uq_grammar_point_identity`` (minus kind/source)."""
    return (hsk_level, category, subcategory, detail, content)


class GrammarHintsOverlay:
    """Lookup German glosses keyed by syllabus identity (not DB id)."""

    def __init__(
        self,
        hints_by_identity: dict[IdentityKey, str],
        category_labels: dict[str, str],
        subcategory_labels: dict[str, str],
    ) -> None:
        self._hints = hints_by_identity
        self._categories = category_labels
        self._subcategories = subcategory_labels

    @classmethod
    def empty(cls) -> GrammarHintsOverlay:
        return cls({}, {}, {})

    @classmethod
    def load(cls, directory: str | Path) -> GrammarHintsOverlay:
        root = Path(directory).expanduser().resolve()
        hints_path = root / HINTS_FILENAME
        labels_path = root / LABELS_FILENAME
        if not hints_path.is_file():
            return cls.empty()

        raw_hints = json.loads(hints_path.read_text(encoding="utf-8"))
        if not isinstance(raw_hints, list):
            raise ValueError(f"Grammar hints overlay must be a list: {hints_path}")

        hints: dict[IdentityKey, str] = {}
        for item in raw_hints:
            if not isinstance(item, dict):
                continue
            key = identity_key(
                int(item["hsk_level"]),
                str(item.get("category") or ""),
                str(item.get("subcategory") or ""),
                str(item.get("detail") or ""),
                str(item.get("content") or ""),
            )
            hint = str(item.get("hint_de") or "").strip()
            if hint:
                hints[key] = hint

        categories: dict[str, str] = {}
        subcategories: dict[str, str] = {}
        if labels_path.is_file():
            raw_labels: dict[str, Any] = json.loads(labels_path.read_text(encoding="utf-8"))
            categories = {
                str(k): str(v)
                for k, v in dict(raw_labels.get("categories") or {}).items()
                if str(v).strip()
            }
            subcategories = {
                str(k): str(v)
                for k, v in dict(raw_labels.get("subcategories") or {}).items()
                if str(v).strip()
            }

        return cls(hints, categories, subcategories)

    def labels_for(
        self,
        *,
        hsk_level: int,
        category: str,
        subcategory: str,
        detail: str,
        content: str,
    ) -> GermanGrammarLabels:
        key = identity_key(hsk_level, category, subcategory, detail, content)
        return GermanGrammarLabels(
            hint_de=self._hints.get(key),
            category_de=self._categories.get(category),
            subcategory_de=self._subcategories.get(subcategory) if subcategory else None,
        )

    @property
    def hint_count(self) -> int:
        return len(self._hints)


@lru_cache(maxsize=4)
def load_grammar_hints(directory: str) -> GrammarHintsOverlay:
    """Cached overlay loader; pass a resolved absolute path string."""
    return GrammarHintsOverlay.load(directory)


def default_grammar_hints() -> GrammarHintsOverlay:
    """Load overlays from ``HSK_GRAMMAR_DIR`` (missing files → empty)."""
    directory = get_settings().hsk_grammar_dir.expanduser().resolve()
    return load_grammar_hints(str(directory))
