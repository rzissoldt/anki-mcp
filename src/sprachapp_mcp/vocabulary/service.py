"""Unified personalized vocabulary queries over the local SQLite database."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, load_only, selectinload

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.anki.scoring import LearningState, aggregate_learning_state
from sprachapp_mcp.db.models import (
    AnkiCard,
    AnkiNote,
    AnkiWordLink,
    Sense,
    SenseSememe,
    SubtlexEntry,
    SyncRun,
    Word,
)
from sprachapp_mcp.hownet.importer import SOURCE
from sprachapp_mcp.vocabulary.contracts import (
    FindRelatedVocabularyRequest,
    FindRelatedVocabularyResponse,
    InspectVocabularyRequest,
    InspectVocabularyResponse,
    RelatedVocabularyCandidate,
    SampledSlot,
    SampleVocabularyRequest,
    SampleVocabularyResponse,
    VocabularyCandidate,
    VocabularyInspection,
)
from sprachapp_mcp.vocabulary.sampling_cache import (
    SamplingEntry,
    SamplingIndex,
    get_or_build_index,
)
from sprachapp_mcp.vocabulary.script import render_surface, render_word, to_simplified

_POS_ALIASES = {
    "n": "noun",
    "noun": "noun",
    "v": "verb",
    "verb": "verb",
    "a": "adjective",
    "adj": "adjective",
    "adjective": "adjective",
    "d": "adverb",
    "adv": "adverb",
    "adverb": "adverb",
    "r": "pronoun",
    "pron": "pronoun",
    "pronoun": "pronoun",
    "p": "preposition",
    "prep": "preposition",
    "preposition": "preposition",
    "c": "conjunction",
    "conj": "conjunction",
    "conjunction": "conjunction",
    "m": "numeral",
    "num": "numeral",
    "numeral": "numeral",
    "q": "classifier",
    "classifier": "classifier",
    "measure": "classifier",
    "u": "particle",
    "particle": "particle",
    "t": "time",
    "time": "time",
    "s": "location",
    "location": "location",
}


def normalize_pos(value: str) -> str:
    """Normalize common SUBTLEX/OpenHowNet POS labels to a stable vocabulary."""
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _POS_ALIASES.get(cleaned, cleaned)


@dataclass(slots=True)
class _WordProfile:
    word: Word
    learning: LearningState
    meaning: str | None
    pos_distribution: dict[str, float]
    frequency_percentile: float


@dataclass(slots=True)
class _CardProgressSnapshot:
    """Minimal card fields for familiarity scoring without a full ORM card."""

    queue: int
    type: int
    interval_days: int
    ease_factor: int
    reps: int
    lapses: int
    is_active: bool


class VocabularyService:
    """Join Anki progress, SUBTLEX frequency/POS, and OpenHowNet semantics."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def inspect(self, request: InspectVocabularyRequest) -> InspectVocabularyResponse:
        normalized_values = [normalize_chinese(value) for value in request.words]
        lookup_values = {
            key for value in normalized_values for key in (value, to_simplified(value))
        }
        words = self._load_words(sorted(lookup_values), include_senses=True)
        by_normalized = {
            key: word for word in words for key in (word.normalized, to_simplified(word.normalized))
        }
        inspections: list[VocabularyInspection] = []
        for requested, normalized in zip(request.words, normalized_values, strict=True):
            word = by_normalized.get(normalized) or by_normalized.get(to_simplified(normalized))
            if word is None:
                inspections.append(VocabularyInspection(word=requested, found=False))
                continue
            profile = self._profile(word)
            active_links = self._active_links(word)
            notes = {link.note.note_id: link.note for link in active_links}
            meanings = sorted({note.meaning for note in notes.values() if note.meaning})
            if not meanings and word.subtlex is not None:
                meanings = list(dict.fromkeys(word.subtlex.translations_json))
            inspections.append(
                VocabularyInspection(
                    word=render_word(word, request.script),
                    found=True,
                    known=bool(active_links),
                    pinyin=word.pinyin,
                    meanings=meanings,
                    pos=sorted(
                        profile.pos_distribution,
                        key=lambda pos: (-profile.pos_distribution[pos], pos),
                    ),
                )
            )
        return InspectVocabularyResponse(words=inspections)

    def sample(self, request: SampleVocabularyRequest) -> SampleVocabularyResponse:
        index = self.get_or_build_sampling_index()
        profiles = [
            entry
            for entry in index.entries
            if request.min_familiarity <= entry.familiarity <= request.max_familiarity
        ]
        by_pos: dict[str, list[SamplingEntry]] = defaultdict(list)
        for entry in profiles:
            for pos, confidence in entry.pos_distribution.items():
                if confidence > 0.0:
                    by_pos[pos].append(entry)

        rng = random.Random(request.seed)
        used_ids: set[int] = set()
        slots: list[SampledSlot] = []
        warnings: list[str] = []

        for requested_slot in request.slots:
            slot_pos = normalize_pos(requested_slot.pos)
            eligible = [
                entry
                for entry in by_pos.get(slot_pos, [])
                if entry.word_id not in used_ids
            ]
            weighted = [
                (entry, self._sample_entry_components(entry, slot_pos, request.strategy))
                for entry in eligible
            ]
            chosen: list[VocabularyCandidate] = []
            for _ in range(min(requested_slot.count, len(weighted))):
                weights = [max(components[3], 0.000_001) for _, components in weighted]
                selected_index = rng.choices(range(len(weighted)), weights=weights, k=1)[0]
                entry, _ = weighted.pop(selected_index)
                used_ids.add(entry.word_id)
                chosen.append(
                    VocabularyCandidate(
                        word=render_surface(entry.simplified, entry.traditional, request.script),
                        pinyin=entry.pinyin,
                        meaning=entry.meaning,
                    )
                )
            if len(chosen) < requested_slot.count:
                warnings.append(
                    f"Only {len(chosen)} of {requested_slot.count} requested "
                    f"{slot_pos} candidates were available."
                )
            slots.append(
                SampledSlot(
                    pos=slot_pos,
                    candidates=chosen,
                )
            )
        return SampleVocabularyResponse(slots=slots, warnings=warnings)

    def get_or_build_sampling_index(self) -> SamplingIndex:
        """Return (and cache) the active-lexicon sampling index for this process."""
        sync_finished_at = self._last_successful_sync_finished_at()
        return get_or_build_index(
            self.session,
            sync_finished_at=sync_finished_at,
            builder=lambda session: VocabularyService(session)._build_sampling_index(
                sync_finished_at
            ),
        )

    def find_related(self, request: FindRelatedVocabularyRequest) -> FindRelatedVocabularyResponse:
        normalized_seeds = {
            key
            for value in request.seed_words
            for key in (
                normalize_chinese(value),
                to_simplified(normalize_chinese(value)),
            )
        }
        seed_words = self._load_words(sorted(normalized_seeds), include_senses=False)
        seed_ids = [word.id for word in seed_words]
        seed_sememes = self._sememe_ids_for_words(seed_ids)
        warnings: list[str] = []
        if not seed_sememes:
            warnings.append("No imported OpenHowNet sememes found for the seed words.")
            return FindRelatedVocabularyResponse(
                candidates=[],
                warnings=warnings,
            )

        candidate_limit = max(200, request.limit * 20)
        candidate_stmt = (
            select(Sense.word_id)
            .join(SenseSememe, SenseSememe.sense_id == Sense.id)
            .where(
                Sense.source == SOURCE,
                SenseSememe.sememe_id.in_(seed_sememes),
            )
            .group_by(Sense.word_id)
            .order_by(func.count(func.distinct(SenseSememe.sememe_id)).desc())
            .limit(candidate_limit)
        )
        if seed_ids:
            candidate_stmt = candidate_stmt.where(Sense.word_id.not_in(seed_ids))
        candidate_ids = list(self.session.scalars(candidate_stmt))
        candidate_sememes_by_word = self._sememe_ids_by_word(candidate_ids)
        ranked_candidates: list[tuple[float, str, RelatedVocabularyCandidate]] = []
        for word in self._load_words_by_ids(candidate_ids, include_senses=True):
            profile = self._profile(word)
            known = bool(self._active_links(word))
            if request.only_known and not known:
                continue
            if request.only_seen and not self._has_seen_card(word):
                continue
            if not (
                request.min_familiarity
                <= profile.learning.familiarity
                <= request.max_familiarity
            ):
                continue
            candidate_sememes = candidate_sememes_by_word.get(word.id, set())
            shared_ids = seed_sememes & candidate_sememes
            if not shared_ids:
                continue
            similarity = len(shared_ids) / math.sqrt(len(seed_sememes) * len(candidate_sememes))
            learning = self._learning_priority(
                profile.learning.familiarity,
                request.strategy,
            )
            score = 0.65 * similarity + 0.20 * learning
            score += 0.15 * profile.frequency_percentile
            ranked_candidates.append(
                (
                    score,
                    word.normalized,
                    RelatedVocabularyCandidate(
                        word=render_word(word, request.script),
                        pinyin=word.pinyin,
                        meaning=profile.meaning,
                        pos=sorted(
                            profile.pos_distribution,
                            key=lambda pos: (-profile.pos_distribution[pos], pos),
                        ),
                    ),
                )
            )
        ranked_candidates.sort(key=lambda item: (-item[0], item[1]))
        return FindRelatedVocabularyResponse(
            candidates=[item[2] for item in ranked_candidates[: request.limit]],
            warnings=warnings,
        )

    def _last_successful_sync_finished_at(self) -> datetime | None:
        return self.session.scalar(
            select(SyncRun.finished_at)
            .where(SyncRun.success.is_(True), SyncRun.finished_at.is_not(None))
            .order_by(SyncRun.finished_at.desc())
            .limit(1)
        )

    def _build_sampling_index(self, sync_finished_at: datetime | None) -> SamplingIndex:
        entries = self._load_sampling_entries()
        by_pos: dict[str, list[SamplingEntry]] = defaultdict(list)
        for entry in entries:
            for pos, confidence in entry.pos_distribution.items():
                if confidence > 0.0:
                    by_pos[pos].append(entry)
        return SamplingIndex(
            sync_finished_at=sync_finished_at,
            entries=entries,
            by_pos=dict(by_pos),
        )

    def _load_sampling_entries(self) -> list[SamplingEntry]:
        active_link = (
            select(AnkiWordLink.id)
            .join(AnkiNote, AnkiNote.note_id == AnkiWordLink.note_id)
            .outerjoin(AnkiCard, AnkiCard.card_id == AnkiWordLink.card_id)
            .where(
                AnkiWordLink.word_id == Word.id,
                AnkiWordLink.mapping_confidence > 0.0,
                AnkiNote.is_active.is_(True),
                AnkiNote.mapping_error.is_(None),
                or_(AnkiWordLink.card_id.is_(None), AnkiCard.is_active.is_(True)),
            )
            .correlate(Word)
            .exists()
        )
        word_rows = self.session.execute(
            select(
                Word.id,
                Word.simplified,
                Word.traditional,
                Word.pinyin,
                SubtlexEntry.pos_distribution_json,
                SubtlexEntry.frequency_percentile,
            )
            .outerjoin(SubtlexEntry, SubtlexEntry.word_id == Word.id)
            .where(active_link)
            .order_by(Word.id)
        ).all()
        if not word_rows:
            return []

        word_ids = [row.id for row in word_rows]
        link_rows = self.session.execute(
            select(
                AnkiWordLink.word_id,
                AnkiNote.meaning,
                AnkiCard.card_id,
                AnkiCard.queue,
                AnkiCard.type,
                AnkiCard.interval_days,
                AnkiCard.ease_factor,
                AnkiCard.reps,
                AnkiCard.lapses,
                AnkiCard.is_active,
            )
            .join(AnkiNote, AnkiNote.note_id == AnkiWordLink.note_id)
            .outerjoin(AnkiCard, AnkiCard.card_id == AnkiWordLink.card_id)
            .where(
                AnkiWordLink.word_id.in_(word_ids),
                AnkiWordLink.mapping_confidence > 0.0,
                AnkiNote.is_active.is_(True),
                AnkiNote.mapping_error.is_(None),
                or_(AnkiWordLink.card_id.is_(None), AnkiCard.is_active.is_(True)),
            )
        ).all()

        meanings: dict[int, str | None] = {}
        cards_by_word: dict[int, dict[int, _CardProgressSnapshot]] = defaultdict(dict)
        for row in link_rows:
            if meanings.get(row.word_id) is None and row.meaning:
                meanings[row.word_id] = row.meaning
            if row.card_id is not None and row.is_active:
                cards_by_word[row.word_id][row.card_id] = _CardProgressSnapshot(
                    queue=row.queue,
                    type=row.type,
                    interval_days=row.interval_days,
                    ease_factor=row.ease_factor,
                    reps=row.reps,
                    lapses=row.lapses,
                    is_active=bool(row.is_active),
                )

        pos_by_word: dict[int, dict[str, float]] = {}
        missing_pos_ids: list[int] = []
        for row in word_rows:
            distribution: dict[str, float] = {}
            if row.pos_distribution_json:
                for raw_pos, confidence in row.pos_distribution_json.items():
                    normalized = normalize_pos(raw_pos)
                    distribution[normalized] = max(
                        distribution.get(normalized, 0.0),
                        float(confidence),
                    )
            if distribution:
                pos_by_word[row.id] = distribution
            else:
                missing_pos_ids.append(row.id)

        if missing_pos_ids:
            sense_rows = self.session.execute(
                select(Sense.word_id, Sense.zh_pos, Sense.en_pos).where(
                    Sense.word_id.in_(missing_pos_ids)
                )
            ).all()
            for sense_row in sense_rows:
                sense_pos = sense_row.zh_pos or sense_row.en_pos
                if not sense_pos:
                    continue
                distribution = pos_by_word.setdefault(sense_row.word_id, {})
                distribution[normalize_pos(sense_pos)] = 1.0

        entries: list[SamplingEntry] = []
        for row in word_rows:
            learning = aggregate_learning_state(cards_by_word.get(row.id, {}).values())
            entries.append(
                SamplingEntry(
                    word_id=row.id,
                    simplified=row.simplified,
                    traditional=row.traditional,
                    pinyin=row.pinyin,
                    meaning=meanings.get(row.id),
                    pos_distribution=pos_by_word.get(row.id, {}),
                    frequency_percentile=(
                        float(row.frequency_percentile)
                        if row.frequency_percentile is not None
                        else 0.0
                    ),
                    familiarity=learning.familiarity,
                )
            )
        return entries

    def _load_words(
        self,
        normalized_values: list[str] | None = None,
        *,
        known_only: bool = False,
        include_senses: bool = False,
    ) -> list[Word]:
        options = [
            selectinload(Word.subtlex),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.note).options(
                load_only(
                    AnkiNote.note_id,
                    AnkiNote.meaning,
                    AnkiNote.is_active,
                    AnkiNote.mapping_error,
                )
            ),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.card).options(
                load_only(
                    AnkiCard.card_id,
                    AnkiCard.note_id,
                    AnkiCard.queue,
                    AnkiCard.type,
                    AnkiCard.interval_days,
                    AnkiCard.ease_factor,
                    AnkiCard.reps,
                    AnkiCard.lapses,
                    AnkiCard.is_active,
                )
            ),
        ]
        if include_senses:
            options.append(
                selectinload(Word.senses).options(
                    load_only(
                        Sense.id,
                        Sense.word_id,
                        Sense.source,
                        Sense.zh_pos,
                        Sense.en_pos,
                    )
                )
            )
        stmt = select(Word).options(*options)
        if normalized_values is not None:
            stmt = stmt.where(Word.normalized.in_(normalized_values))
        if known_only:
            stmt = stmt.where(Word.anki_links.any())
        return list(self.session.scalars(stmt.order_by(Word.id)).unique())

    def _load_words_by_ids(
        self,
        word_ids: list[int],
        *,
        include_senses: bool = False,
    ) -> list[Word]:
        if not word_ids:
            return []
        options = [
            selectinload(Word.subtlex),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.note).options(
                load_only(
                    AnkiNote.note_id,
                    AnkiNote.meaning,
                    AnkiNote.is_active,
                    AnkiNote.mapping_error,
                )
            ),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.card).options(
                load_only(
                    AnkiCard.card_id,
                    AnkiCard.note_id,
                    AnkiCard.queue,
                    AnkiCard.type,
                    AnkiCard.interval_days,
                    AnkiCard.ease_factor,
                    AnkiCard.reps,
                    AnkiCard.lapses,
                    AnkiCard.is_active,
                )
            ),
        ]
        if include_senses:
            options.append(
                selectinload(Word.senses).options(
                    load_only(
                        Sense.id,
                        Sense.word_id,
                        Sense.source,
                        Sense.zh_pos,
                        Sense.en_pos,
                    )
                )
            )
        stmt = select(Word).where(Word.id.in_(word_ids)).options(*options)
        return list(self.session.scalars(stmt).unique())

    def _sememe_ids_for_words(self, word_ids: list[int]) -> set[int]:
        if not word_ids:
            return set()
        return set(
            self.session.scalars(
                select(SenseSememe.sememe_id)
                .join(Sense, Sense.id == SenseSememe.sense_id)
                .where(Sense.source == SOURCE, Sense.word_id.in_(word_ids))
            )
        )

    def _sememe_ids_by_word(self, word_ids: list[int]) -> dict[int, set[int]]:
        if not word_ids:
            return {}
        rows = self.session.execute(
            select(Sense.word_id, SenseSememe.sememe_id)
            .join(SenseSememe, SenseSememe.sense_id == Sense.id)
            .where(Sense.source == SOURCE, Sense.word_id.in_(word_ids))
        ).all()
        result: dict[int, set[int]] = defaultdict(set)
        for word_id, sememe_id in rows:
            result[word_id].add(sememe_id)
        return result

    @staticmethod
    def _active_links(word: Word) -> list[AnkiWordLink]:
        return [
            link
            for link in word.anki_links
            if link.mapping_confidence > 0.0
            and link.note.is_active
            and link.note.mapping_error is None
            and (link.card is None or link.card.is_active)
        ]

    @classmethod
    def _has_seen_card(cls, word: Word) -> bool:
        return any(
            link.card is not None and link.card.reps > 0
            for link in cls._active_links(word)
        )

    def _profile(self, word: Word) -> _WordProfile:
        links = self._active_links(word)
        cards_by_id = {link.card.card_id: link.card for link in links if link.card is not None}
        learning = aggregate_learning_state(cards_by_id.values())
        meaning = next((link.note.meaning for link in links if link.note.meaning), None)
        pos_distribution: dict[str, float] = {}
        if word.subtlex is not None:
            for raw_pos, confidence in word.subtlex.pos_distribution_json.items():
                normalized = normalize_pos(raw_pos)
                pos_distribution[normalized] = max(
                    pos_distribution.get(normalized, 0.0),
                    float(confidence),
                )
        if not pos_distribution:
            for sense in word.senses:
                sense_pos = sense.zh_pos or sense.en_pos
                if sense_pos:
                    pos_distribution[normalize_pos(sense_pos)] = 1.0
        return _WordProfile(
            word=word,
            learning=learning,
            meaning=meaning,
            pos_distribution=pos_distribution,
            frequency_percentile=word.subtlex.frequency_percentile
            if word.subtlex is not None
            else 0.0,
        )

    @staticmethod
    def _sample_entry_components(
        entry: SamplingEntry,
        pos: str,
        strategy: str,
    ) -> tuple[float, float, float, float]:
        learning = VocabularyService._learning_priority(entry.familiarity, strategy)
        frequency = entry.frequency_percentile
        pos_fit = entry.pos_distribution.get(pos, 0.0)
        total = 0.50 * learning + 0.30 * frequency + 0.20 * pos_fit
        return learning, frequency, pos_fit, total

    @staticmethod
    def _learning_priority(familiarity: float, strategy: str) -> float:
        if strategy == "comfort":
            return familiarity
        elif strategy == "challenge":
            return 1.0 - familiarity
        elif strategy == "balanced":
            return 1.0 - abs(familiarity - 0.5) * 2.0
        return max(0.0, 1.0 - abs(familiarity - 0.55) / 0.55)
