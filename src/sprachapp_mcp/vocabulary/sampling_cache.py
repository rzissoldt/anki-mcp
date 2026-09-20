"""Process-level cache for the active Anki vocabulary sampling index."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock

from sqlalchemy.orm import Session


@dataclass(slots=True, frozen=True)
class SamplingEntry:
    """Session-independent word snapshot used by weighted POS sampling."""

    word_id: int
    simplified: str
    traditional: str | None
    pinyin: str | None
    meaning: str | None
    pos_distribution: dict[str, float]
    frequency_percentile: float
    familiarity: float


@dataclass(slots=True)
class SamplingIndex:
    """Cached lexicon indexed by normalized POS for fast slot draws."""

    sync_finished_at: datetime | None
    entries: list[SamplingEntry]
    by_pos: dict[str, list[SamplingEntry]] = field(default_factory=dict)


_lock = Lock()
_index: SamplingIndex | None = None


def get_cached_index() -> SamplingIndex | None:
    """Return the current process cache, if any."""
    return _index


def set_cached_index(index: SamplingIndex) -> None:
    """Replace the process sampling cache."""
    global _index
    with _lock:
        _index = index


def clear_cached_index() -> None:
    """Drop the process sampling cache (tests / invalidation)."""
    global _index
    with _lock:
        _index = None


def get_or_build_index(
    session: Session,
    *,
    sync_finished_at: datetime | None,
    builder: Callable[[Session], SamplingIndex],
) -> SamplingIndex:
    """Return a valid cache or rebuild under lock when sync generation changed."""
    global _index
    cached = _index
    if cached is not None and cached.sync_finished_at == sync_finished_at:
        return cached
    with _lock:
        cached = _index
        if cached is not None and cached.sync_finished_at == sync_finished_at:
            return cached
        built = builder(session)
        _index = built
        return built
