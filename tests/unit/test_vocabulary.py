"""Tests for learning scores and the unified vocabulary engine."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sprachapp_mcp.anki.fake import FakeAnkiProvider
from sprachapp_mcp.anki.provider import AnkiCardInfo, AnkiNoteInfo
from sprachapp_mcp.anki.scoring import aggregate_learning_state, score_card
from sprachapp_mcp.anki.sync import AnkiSyncService
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import (
    AnkiCard,
    Sememe,
    Sense,
    SenseSememe,
    SubtlexEntry,
    Word,
)
from sprachapp_mcp.vocabulary.contracts import (
    FindRelatedVocabularyRequest,
    InspectVocabularyRequest,
    SampleVocabularyRequest,
    VocabularySlot,
)
from sprachapp_mcp.vocabulary.service import VocabularyService


def _card(
    card_id: int,
    *,
    interval: int,
    reps: int,
    lapses: int = 0,
    card_type: int = 2,
) -> AnkiCard:
    return AnkiCard(
        card_id=card_id,
        note_id=card_id,
        deck_name="Chinese",
        queue=2,
        type=card_type,
        due=0,
        interval_days=interval,
        ease_factor=2500,
        reps=reps,
        lapses=lapses,
        is_active=True,
    )


def test_learning_scores_are_bounded_and_conservative() -> None:
    new = _card(1, interval=0, reps=0, card_type=0)
    mature = _card(2, interval=120, reps=30)
    weak = _card(3, interval=2, reps=10, lapses=7)

    assert score_card(new) == 0.0
    assert 0.0 < score_card(weak) < score_card(mature) <= 1.0

    state = aggregate_learning_state([mature, weak])
    assert state.card_count == 2
    assert state.minimum_card_familiarity == score_card(weak)
    assert state.minimum_card_familiarity <= state.familiarity < state.mean_card_familiarity


def _seed_engine(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    provider = FakeAnkiProvider(
        decks=["Chinese"],
        notes=sample_notes[:2],
        cards=[card for card in sample_cards if card.note_id in {1, 2}],
    )
    result = AnkiSyncService(provider, session, settings).sync(mode="full")
    assert result.success
    words = {word.normalized: word for word in session.scalars(select(Word)).all()}
    words["比赛"].traditional = "比賽"
    session.add_all(
        [
            SubtlexEntry(
                word=words["比赛"],
                word_count=200,
                frequency_per_million=6.0,
                frequency_rank=2,
                frequency_percentile=0.8,
                dominant_pos="n",
                dominant_pos_count=140,
                dominant_pos_ratio=0.7,
                pos_counts_json={"n": 140, "v": 60},
                pos_distribution_json={"n": 0.7, "v": 0.3},
                translations_json=["competition"],
                source_row=1,
            ),
            SubtlexEntry(
                word=words["参加"],
                word_count=300,
                frequency_per_million=9.0,
                frequency_rank=1,
                frequency_percentile=1.0,
                dominant_pos="v",
                dominant_pos_count=270,
                dominant_pos_ratio=0.9,
                pos_counts_json={"v": 270, "n": 30},
                pos_distribution_json={"v": 0.9, "n": 0.1},
                translations_json=["participate"],
                source_row=2,
            ),
        ]
    )
    event = Sememe(name_en="event", name_zh="事件", frequency=10)
    competition = Sense(
        word=words["比赛"],
        source="openhownet",
        source_sense_id="competition",
        zh_gloss="比赛",
        en_gloss="competition",
        zh_pos="noun",
        en_pos="noun",
        definition="event",
        sememe_tree_json=[],
    )
    participate = Sense(
        word=words["参加"],
        source="openhownet",
        source_sense_id="participate",
        zh_gloss="参加",
        en_gloss="participate",
        zh_pos="verb",
        en_pos="verb",
        definition="event",
        sememe_tree_json=[],
    )
    session.add_all([event, competition, participate])
    session.flush()
    session.add_all(
        [
            SenseSememe(
                sense=competition,
                sememe=event,
                depth=0,
                tree_path="0",
            ),
            SenseSememe(
                sense=participate,
                sememe=event,
                depth=0,
                tree_path="0",
            ),
        ]
    )
    session.commit()


def test_inspect_and_seeded_pos_sampling(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _seed_engine(session, settings, sample_notes, sample_cards)
    service = VocabularyService(session)

    inspection = service.inspect(InspectVocabularyRequest(words=["比赛", "不存在"]))
    assert inspection.words[0].found is True
    assert inspection.words[0].known is True
    assert inspection.words[0].meanings
    assert inspection.words[0].pos == ["noun", "verb"]
    assert inspection.words[1].found is False

    request = SampleVocabularyRequest(
        slots=[
            VocabularySlot(pos="noun", count=1),
            VocabularySlot(pos="verb", count=1),
        ],
        strategy="reinforcement",
        seed=42,
    )
    first = service.sample(request)
    second = service.sample(request)
    assert first == second
    selected = [slot.candidates[0] for slot in first.slots]
    assert {candidate.word for candidate in selected} == {"比赛", "参加"}
    assert [slot.pos for slot in first.slots] == ["noun", "verb"]
    assert all(candidate.meaning for candidate in selected)
    assert not first.warnings

    traditional = service.sample(request.model_copy(update={"script": "traditional"}))
    assert {candidate.word for slot in traditional.slots for candidate in slot.candidates} == {
        "比賽",
        "參加",
    }

    traditional_inspection = service.inspect(
        InspectVocabularyRequest(words=["比賽"], script="traditional")
    )
    assert traditional_inspection.words[0].found is True
    assert traditional_inspection.words[0].word == "比賽"


def test_sampling_shortage_and_related_known_words(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    _seed_engine(session, settings, sample_notes, sample_cards)
    service = VocabularyService(session)

    sampled = service.sample(
        SampleVocabularyRequest(
            slots=[VocabularySlot(pos="adjective", count=2)],
            seed=1,
        )
    )
    assert sampled.slots[0].candidates == []
    assert sampled.warnings

    related = service.find_related(
        FindRelatedVocabularyRequest(seed_words=["比赛"], only_known=True)
    )
    assert [candidate.word for candidate in related.candidates] == ["参加"]
    assert related.candidates[0].pos == ["verb", "noun"]
    assert related.candidates[0].model_dump() == {
        "word": "参加",
        "pinyin": related.candidates[0].pinyin,
        "meaning": related.candidates[0].meaning,
        "pos": ["verb", "noun"],
    }

    unseen_card = session.get(AnkiCard, 21)
    assert unseen_card is not None
    unseen_card.reps = 0
    unseen_card.type = 0
    session.flush()

    related_seen_only = service.find_related(
        FindRelatedVocabularyRequest(seed_words=["比赛"])
    )
    assert related_seen_only.candidates == []

    related_including_unseen = service.find_related(
        FindRelatedVocabularyRequest(
            seed_words=["比赛"],
            only_seen=False,
            strategy="challenge",
            max_familiarity=0.0,
        )
    )
    assert [candidate.word for candidate in related_including_unseen.candidates] == ["参加"]


def test_related_learning_strategies_target_expected_familiarity() -> None:
    priority = VocabularyService._learning_priority

    assert priority(0.2, "challenge") > priority(0.8, "challenge")
    assert priority(0.8, "comfort") > priority(0.2, "comfort")
    assert priority(0.5, "balanced") > priority(0.1, "balanced")
    assert priority(0.55, "reinforcement") > priority(0.1, "reinforcement")


def test_sampling_cache_reuses_index_and_invalidates_on_sync(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    from datetime import UTC, datetime

    from sprachapp_mcp.db.models import SyncRun
    from sprachapp_mcp.vocabulary.sampling_cache import clear_cached_index, get_cached_index

    _seed_engine(session, settings, sample_notes, sample_cards)
    clear_cached_index()
    service = VocabularyService(session)
    request = SampleVocabularyRequest(
        slots=[VocabularySlot(pos="noun", count=1)],
        seed=7,
    )

    first = service.sample(request)
    cached = get_cached_index()
    assert cached is not None
    assert len(cached.entries) == 2
    second = service.sample(request)
    assert first == second
    assert get_cached_index() is cached

    session.add(
        SyncRun(
            provider="fake",
            mode="full",
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
            success=True,
        )
    )
    session.flush()
    rebuilt = service.get_or_build_sampling_index()
    assert rebuilt is not cached
    assert rebuilt.sync_finished_at is not None
    assert get_cached_index() is rebuilt


def test_sampling_works_without_loading_sememe_trees(
    session: Session,
    settings: Settings,
    sample_notes: list[AnkiNoteInfo],
    sample_cards: list[AnkiCardInfo],
) -> None:
    """Regression: sample must not require HowNet sense/sememe graphs."""
    _seed_engine(session, settings, sample_notes, sample_cards)
    # Inflate sense payload to make accidental eager loads expensive/obvious.
    for sense in session.scalars(select(Sense)).all():
        sense.sememe_tree_json = [{"heavy": "x" * 1000} for _ in range(20)]
        sense.definition = "x" * 5000
    session.flush()

    from sprachapp_mcp.vocabulary.sampling_cache import clear_cached_index

    clear_cached_index()
    sampled = VocabularyService(session).sample(
        SampleVocabularyRequest(
            slots=[VocabularySlot(pos="noun", count=1), VocabularySlot(pos="verb", count=1)],
            seed=3,
        )
    )
    assert {candidate.word for slot in sampled.slots for candidate in slot.candidates} == {
        "比赛",
        "参加",
    }
