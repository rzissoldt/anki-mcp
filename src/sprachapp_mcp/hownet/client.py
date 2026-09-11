"""Stable adapter around the OpenHowNet 2.0 package."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from sprachapp_mcp.errors import HownetUnavailableError

RESOURCE_FILES = (
    "resources/HowNet_dict_complete",
    "resources/sememe_all",
    "resources/sememe_triples_taxonomy.txt",
)


@dataclass(frozen=True, slots=True)
class HownetSememeNode:
    name_en: str
    name_zh: str
    frequency: int
    role: str | None = None
    children: list[HownetSememeNode] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name_en": self.name_en,
            "name_zh": self.name_zh,
            "frequency": self.frequency,
            "role": self.role,
            "children": [child.to_dict() for child in self.children],
        }


@dataclass(frozen=True, slots=True)
class HownetSenseData:
    sense_id: str
    zh_word: str
    en_word: str
    zh_pos: str | None
    en_pos: str | None
    definition: str
    sememe_tree: list[HownetSememeNode]
    sentiment: str | None = None
    examples_zh: list[str] = field(default_factory=list)
    examples_en: list[str] = field(default_factory=list)
    remarks: str | None = None


class HownetSource(Protocol):
    """Input boundary used by the importer and deterministic tests."""

    def download(self) -> None: ...

    def resource_signature(self) -> str: ...

    def iter_senses(self) -> Iterable[HownetSenseData]: ...


class OpenHownetSource:
    """Read OpenHowNet resources from an application-controlled local directory."""

    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()

    def _configure_package(self) -> Any:
        try:
            import OpenHowNet  # type: ignore[import-untyped]
            from OpenHowNet import Download
        except ImportError as exc:
            raise HownetUnavailableError(
                "OpenHowNet is not installed. Install project dependencies first."
            ) from exc
        self.data_dir.mkdir(parents=True, exist_ok=True)
        Download.OPENHOWNET_RESOURCE_PATH = str(self.data_dir)
        return OpenHowNet

    def download(self) -> None:
        package = self._configure_package()
        try:
            package.download()
        except Exception as exc:
            raise HownetUnavailableError(
                f"Could not download OpenHowNet resources into {self.data_dir}."
            ) from exc

    def resource_signature(self) -> str:
        digest = hashlib.sha256()
        for relative in RESOURCE_FILES:
            path = self.data_dir / relative
            if not path.is_file():
                raise HownetUnavailableError(
                    f"OpenHowNet resource {path} is missing; run `sprachapp setup hownet`."
                )
            digest.update(relative.encode())
            try:
                with path.open("rb") as handle:
                    while chunk := handle.read(1024 * 1024):
                        digest.update(chunk)
            except OSError as exc:
                raise HownetUnavailableError(
                    f"Could not read OpenHowNet resource {path}."
                ) from exc
        return digest.hexdigest()

    def iter_senses(self) -> Iterable[HownetSenseData]:
        package = self._configure_package()
        try:
            dictionary = package.HowNetDict()
            senses = dictionary.get_all_senses()
        except Exception as exc:
            raise HownetUnavailableError(
                "Could not initialize OpenHowNet from local core resources."
            ) from exc

        for sense in senses:
            try:
                root = sense.get_sememe_tree(return_node=True)
                tree = [self._convert_node(node) for node in root.children]
                yield HownetSenseData(
                    sense_id=str(sense.No),
                    zh_word=str(sense.zh_word),
                    en_word=str(sense.en_word),
                    zh_pos=self._optional_text(sense.zh_grammar),
                    en_pos=self._optional_text(sense.en_grammar),
                    definition=str(sense.Def),
                    sememe_tree=tree,
                )
            except Exception as exc:
                raise HownetUnavailableError(
                    f"Could not decode OpenHowNet sense {getattr(sense, 'No', '?')}."
                ) from exc

    @classmethod
    def _convert_node(cls, node: Any) -> HownetSememeNode:
        value = node.name
        if hasattr(value, "en") and hasattr(value, "zh"):
            name_en = str(value.en)
            name_zh = str(value.zh)
            frequency = int(value.freq)
        else:
            name_en = str(value)
            name_zh = str(value)
            frequency = 0
        return HownetSememeNode(
            name_en=name_en,
            name_zh=name_zh,
            frequency=frequency,
            role=cls._optional_text(getattr(node, "role", None)),
            children=[cls._convert_node(child) for child in node.children],
        )

    @staticmethod
    def _optional_text(value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text if text and text.lower() != "none" else None
