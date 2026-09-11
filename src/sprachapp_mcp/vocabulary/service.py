"""Unified personalized vocabulary queries over the local SQLite database."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.anki.scoring import LearningState, aggregate_learning_state
from sprachapp_mcp.db.models import (
    AnkiWordLink,
    Sense,
    SenseSememe,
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
from sprachapp_mcp.vocabulary.script import render_word, to_simplified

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


class VocabularyService:
    """Join Anki progress, SUBTLEX frequency/POS, and OpenHowNet semantics."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def inspect(self, request: InspectVocabularyRequest) -> InspectVocabularyResponse:
        normalized_values = [normalize_chinese(value) for value in request.words]
        lookup_values = {
            key for value in normalized_values for key in (value, to_simplified(value))
        }
        words = self._load_words(sorted(lookup_values))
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
                    sememes=sorted(
                        {
                            node.sememe.name_en
                            for sense in word.senses
                            if sense.source == SOURCE
                            for node in sense.sememe_nodes
                        }
                    ),
                )
            )
        return InspectVocabularyResponse(words=inspections)

    def sample(self, request: SampleVocabularyRequest) -> SampleVocabularyResponse:
        profiles = [
            self._profile(word)
            for word in self._load_words(known_only=True)
            if self._active_links(word)
        ]
        profiles = [
            profile
            for profile in profiles
            if request.min_familiarity <= profile.learning.familiarity <= request.max_familiarity
        ]
        rng = random.Random(request.seed)
        used_ids: set[int] = set()
        slots: list[SampledSlot] = []
        warnings: list[str] = []

        for requested_slot in request.slots:
            slot_pos = normalize_pos(requested_slot.pos)
            eligible = [
                profile
                for profile in profiles
                if profile.word.id not in used_ids
                and profile.pos_distribution.get(slot_pos, 0.0) > 0.0
            ]
            weighted = [
                (profile, self._sample_components(profile, slot_pos, request.strategy))
                for profile in eligible
            ]
            chosen: list[VocabularyCandidate] = []
            for _ in range(min(requested_slot.count, len(weighted))):
                weights = [max(components[3], 0.000_001) for _, components in weighted]
                selected_index = rng.choices(range(len(weighted)), weights=weights, k=1)[0]
                profile, _ = weighted.pop(selected_index)
                used_ids.add(profile.word.id)
                chosen.append(
                    VocabularyCandidate(
                        word=render_word(profile.word, request.script),
                        pinyin=profile.word.pinyin,
                        meaning=profile.meaning,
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

    def find_related(self, request: FindRelatedVocabularyRequest) -> FindRelatedVocabularyResponse:
        normalized_seeds = {
            key
            for value in request.seed_words
            for key in (
                normalize_chinese(value),
                to_simplified(normalize_chinese(value)),
            )
        }
        seed_words = self._load_words(sorted(normalized_seeds))
        seed_sememes = {
            node.sememe_id
            for word in seed_words
            for sense in word.senses
            if sense.source == SOURCE
            for node in sense.sememe_nodes
        }
        warnings: list[str] = []
        if not seed_sememes:
            warnings.append("No imported OpenHowNet sememes found for the seed words.")
            return FindRelatedVocabularyResponse(
                seed_words=request.seed_words,
                candidates=[],
                warnings=warnings,
            )

        candidate_limit = max(200, request.limit * 20)
        candidate_ids = list(
            self.session.scalars(
                select(Sense.word_id)
                .join(SenseSememe, SenseSememe.sense_id == Sense.id)
                .where(
                    Sense.source == SOURCE,
                    SenseSememe.sememe_id.in_(seed_sememes),
                    Sense.word_id.not_in([word.id for word in seed_words]),
                )
                .group_by(Sense.word_id)
                .order_by(func.count(func.distinct(SenseSememe.sememe_id)).desc())
                .limit(candidate_limit)
            )
        )
        ranked_candidates: list[tuple[float, str, RelatedVocabularyCandidate]] = []
        for word in self._load_words_by_ids(candidate_ids):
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
            candidate_sememes = {
                node.sememe_id
                for sense in word.senses
                if sense.source == SOURCE
                for node in sense.sememe_nodes
            }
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
            shared_names = sorted(
                {
                    node.sememe.name_en
                    for sense in word.senses
                    for node in sense.sememe_nodes
                    if node.sememe_id in shared_ids
                }
            )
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
                        shared_sememes=shared_names,
                    ),
                )
            )
        ranked_candidates.sort(key=lambda item: (-item[0], item[1]))
        return FindRelatedVocabularyResponse(
            seed_words=request.seed_words,
            candidates=[item[2] for item in ranked_candidates[: request.limit]],
            warnings=warnings,
        )

    def _load_words(
        self,
        normalized_values: list[str] | None = None,
        *,
        known_only: bool = False,
    ) -> list[Word]:
        stmt = select(Word).options(
            selectinload(Word.subtlex),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.note),
            selectinload(Word.anki_links).selectinload(AnkiWordLink.card),
            selectinload(Word.senses)
            .selectinload(Sense.sememe_nodes)
            .selectinload(SenseSememe.sememe),
        )
        if normalized_values is not None:
            stmt = stmt.where(Word.normalized.in_(normalized_values))
        if known_only:
            stmt = stmt.where(Word.anki_links.any())
        return list(self.session.scalars(stmt.order_by(Word.id)).unique())

    def _load_words_by_ids(self, word_ids: list[int]) -> list[Word]:
        if not word_ids:
            return []
        return self._load_words_for_ids(word_ids)

    def _load_words_for_ids(self, word_ids: list[int]) -> list[Word]:
        stmt = (
            select(Word)
            .where(Word.id.in_(word_ids))
            .options(
                selectinload(Word.subtlex),
                selectinload(Word.anki_links).selectinload(AnkiWordLink.note),
                selectinload(Word.anki_links).selectinload(AnkiWordLink.card),
                selectinload(Word.senses)
                .selectinload(Sense.sememe_nodes)
                .selectinload(SenseSememe.sememe),
            )
        )
        return list(self.session.scalars(stmt).unique())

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
    def _sample_components(
        profile: _WordProfile,
        pos: str,
        strategy: str,
    ) -> tuple[float, float, float, float]:
        familiarity = profile.learning.familiarity
        learning = VocabularyService._learning_priority(familiarity, strategy)
        frequency = profile.frequency_percentile
        pos_fit = profile.pos_distribution.get(pos, 0.0)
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

