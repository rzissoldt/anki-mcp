"""Pedagogical role/family overlays for HSK grammar structures."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from sprachapp_mcp.config import get_settings
from sprachapp_mcp.grammar.hints import IdentityKey, identity_key

ROLES_FILENAME = "roles.json"

StructureRole = Literal["core", "focus"]

STRUCTURE_FAMILIES: frozenset[str] = frozenset(
    {
        "predicate",
        "shi_you",
        "question",
        "aspect",
        "existence",
        "serial",
        "ba",
        "bei",
        "bi",
        "shi_de",
        "pivotal",
        "compound",
        "fixed_pattern",
        "fixed_phrase",
        "numbers_time",
        "discourse",
    }
)

StructureFamily = Literal[
    "predicate",
    "shi_you",
    "question",
    "aspect",
    "existence",
    "serial",
    "ba",
    "bei",
    "bi",
    "shi_de",
    "pivotal",
    "compound",
    "fixed_pattern",
    "fixed_phrase",
    "numbers_time",
    "discourse",
]


@dataclass(frozen=True, slots=True)
class StructureRoleLabels:
    role: StructureRole | None
    family: StructureFamily | None


class GrammarRolesOverlay:
    """Lookup pedagogical role/family keyed by syllabus identity (not DB id)."""

    def __init__(
        self,
        roles_by_identity: dict[IdentityKey, StructureRoleLabels],
    ) -> None:
        self._roles = roles_by_identity

    @classmethod
    def empty(cls) -> GrammarRolesOverlay:
        return cls({})

    @classmethod
    def load(cls, directory: str | Path) -> GrammarRolesOverlay:
        root = Path(directory).expanduser().resolve()
        roles_path = root / ROLES_FILENAME
        if not roles_path.is_file():
            return cls.empty()

        raw = json.loads(roles_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError(f"Grammar roles overlay must be a list: {roles_path}")

        roles: dict[IdentityKey, StructureRoleLabels] = {}
        for item in raw:
            if not isinstance(item, dict):
                continue
            role_raw = str(item.get("role") or "").strip()
            family_raw = str(item.get("family") or "").strip()
            if role_raw not in {"core", "focus"}:
                continue
            if family_raw not in STRUCTURE_FAMILIES:
                continue
            key = identity_key(
                int(item["hsk_level"]),
                str(item.get("category") or ""),
                str(item.get("subcategory") or ""),
                str(item.get("detail") or ""),
                str(item.get("content") or ""),
            )
            roles[key] = StructureRoleLabels(
                role=role_raw,  # type: ignore[arg-type]
                family=family_raw,  # type: ignore[arg-type]
            )

        return cls(roles)

    def labels_for(
        self,
        *,
        hsk_level: int,
        category: str,
        subcategory: str,
        detail: str,
        content: str,
    ) -> StructureRoleLabels:
        key = identity_key(hsk_level, category, subcategory, detail, content)
        return self._roles.get(key, StructureRoleLabels(role=None, family=None))

    @property
    def role_count(self) -> int:
        return len(self._roles)


@lru_cache(maxsize=4)
def load_grammar_roles(directory: str) -> GrammarRolesOverlay:
    """Cached overlay loader; pass a resolved absolute path string."""
    return GrammarRolesOverlay.load(directory)


def default_grammar_roles() -> GrammarRolesOverlay:
    """Load overlays from ``HSK_GRAMMAR_DIR`` (missing files → empty)."""
    directory = get_settings().hsk_grammar_dir.expanduser().resolve()
    return load_grammar_roles(str(directory))
