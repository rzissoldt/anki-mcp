"""Read-only queries over imported OpenHowNet data."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.db.models import AnkiWordLink, Sememe, Sense, Word
from sprachapp_mcp.hownet.importer import SOURCE


@dataclass(frozen=True, slots=True)
class HownetSenseLookup:
    sense_id: str
    zh_word: str
    en_word: str
    zh_pos: str | None
    en_pos: str | None
    definition: str
    sentiment: str | None
    examples_zh: list[str]
    examples_en: list[str]
    remarks: str | None
    sememe_list: list[dict[str, Any]]
    sememe_tree: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class HownetLookup:
    word: str
    normalized: str
    sense_status: str
    senses: list[HownetSenseLookup]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class HownetService:
    """Serve OpenHowNet lookups exclusively from local SQLite."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def inspect(self, value: str) -> HownetLookup | None:
        normalized = normalize_chinese(value)
        row = self.session.execute(
            select(Word, Sense)
            .join(Sense, Sense.word_id == Word.id)
            .where(Word.normalized == normalized, Sense.source == SOURCE)
            .order_by(Sense.source_sense_id)
        ).all()
        if not row:
            return None

        word = row[0][0]
        senses = [self._sense_lookup(sense) for _, sense in row]
        return HownetLookup(
            word=word.simplified,
            normalized=word.normalized,
            sense_status="matched" if len(senses) == 1 else "ambiguous",
            senses=senses,
        )

    def stats(self) -> dict[str, int | float]:
        total_words = int(self.session.scalar(select(func.count(Word.id))) or 0)
        senses = int(
            self.session.scalar(
                select(func.count(Sense.id)).where(Sense.source == SOURCE)
            )
            or 0
        )
        sememes = int(self.session.scalar(select(func.count(Sememe.id))) or 0)
        matched_words = int(
            self.session.scalar(
                select(func.count(func.distinct(Sense.word_id))).where(Sense.source == SOURCE)
            )
            or 0
        )
        anki_words = int(
            self.session.scalar(select(func.count(func.distinct(AnkiWordLink.word_id)))) or 0
        )
        anki_matches = int(
            self.session.scalar(
                select(func.count(func.distinct(AnkiWordLink.word_id)))
                .join(Sense, Sense.word_id == AnkiWordLink.word_id)
                .where(Sense.source == SOURCE)
            )
            or 0
        )
        return {
            "hownet_senses": senses,
            "hownet_sememes": sememes,
            "hownet_words": matched_words,
            "hownet_word_coverage": matched_words / total_words if total_words else 0.0,
            "anki_hownet_matches": anki_matches,
            "anki_hownet_coverage": anki_matches / anki_words if anki_words else 0.0,
        }

    @staticmethod
    def _sense_lookup(sense: Sense) -> HownetSenseLookup:
        sememe_list: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()

        def visit(nodes: list[dict[str, Any]]) -> None:
            for node in nodes:
                key = (str(node["name_en"]), str(node["name_zh"]))
                if key not in seen:
                    seen.add(key)
                    sememe_list.append(
                        {
                            "name_en": key[0],
                            "name_zh": key[1],
                            "frequency": int(node.get("frequency", 0)),
                        }
                    )
                visit(list(node.get("children", [])))

        tree = list(sense.sememe_tree_json)
        visit(tree)
        return HownetSenseLookup(
            sense_id=sense.source_sense_id,
            zh_word=sense.zh_gloss,
            en_word=sense.en_gloss,
            zh_pos=sense.zh_pos,
            en_pos=sense.en_pos,
            definition=sense.definition,
            sentiment=sense.sentiment,
            examples_zh=list(sense.examples_zh_json),
            examples_en=list(sense.examples_en_json),
            remarks=sense.remarks,
            sememe_list=sememe_list,
            sememe_tree=tree,
        )
