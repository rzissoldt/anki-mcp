"""Read-only SUBTLEX lookup API."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.db.models import AnkiWordLink, SubtlexEntry, Word


@dataclass(frozen=True, slots=True)
class SubtlexLookup:
    word: str
    normalized: str
    word_count: int
    frequency_per_million: float
    log_frequency: float | None
    contextual_diversity: int | None
    contextual_diversity_percent: float | None
    log_contextual_diversity: float | None
    frequency_rank: int
    frequency_percentile: float
    dominant_pos: str | None
    dominant_pos_count: int | None
    dominant_pos_ratio: float | None
    pos_counts: dict[str, int]
    pos_distribution: dict[str, float]
    pinyin: str | None
    translations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class SubtlexService:
    """Query imported SUBTLEX data without touching the source file."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def inspect(self, value: str) -> SubtlexLookup | None:
        normalized = normalize_chinese(value)
        stmt = (
            select(Word, SubtlexEntry)
            .join(SubtlexEntry, SubtlexEntry.word_id == Word.id)
            .where(Word.normalized == normalized)
        )
        row = self.session.execute(stmt).first()
        if row is None:
            return None
        word, entry = row
        return SubtlexLookup(
            word=word.simplified,
            normalized=word.normalized,
            word_count=entry.word_count,
            frequency_per_million=entry.frequency_per_million,
            log_frequency=entry.log_frequency,
            contextual_diversity=entry.contextual_diversity,
            contextual_diversity_percent=entry.contextual_diversity_percent,
            log_contextual_diversity=entry.log_contextual_diversity,
            frequency_rank=entry.frequency_rank,
            frequency_percentile=entry.frequency_percentile,
            dominant_pos=entry.dominant_pos,
            dominant_pos_count=entry.dominant_pos_count,
            dominant_pos_ratio=entry.dominant_pos_ratio,
            pos_counts=dict(entry.pos_counts_json),
            pos_distribution=dict(entry.pos_distribution_json),
            pinyin=entry.pinyin or word.pinyin,
            translations=list(entry.translations_json),
        )

    def stats(self) -> dict[str, int | float]:
        total_words = int(self.session.scalar(select(func.count(Word.id))) or 0)
        entries = int(self.session.scalar(select(func.count(SubtlexEntry.word_id))) or 0)
        anki_words = int(
            self.session.scalar(select(func.count(func.distinct(AnkiWordLink.word_id)))) or 0
        )
        anki_matches = int(
            self.session.scalar(
                select(func.count(func.distinct(AnkiWordLink.word_id))).join(
                    SubtlexEntry,
                    SubtlexEntry.word_id == AnkiWordLink.word_id,
                )
            )
            or 0
        )
        return {
            "words_total": total_words,
            "subtlex_entries": entries,
            "anki_words": anki_words,
            "anki_subtlex_matches": anki_matches,
            "anki_subtlex_coverage": anki_matches / anki_words if anki_words else 0.0,
        }
