"""HTTP routes for practice and stack statistics."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from sprachapp_mcp.api.deps import get_db_session
from sprachapp_mcp.db.repository import AnkiRepository
from sprachapp_mcp.grammar.service import GrammarService
from sprachapp_mcp.hownet.service import HownetService
from sprachapp_mcp.practice.contracts import (
    ChineseScript,
    PracticeStatsMode,
    StatsOrder,
    StructureStatsRequest,
    StructureStatsSort,
    VocabularyStatsRequest,
    VocabularyStatsSort,
)
from sprachapp_mcp.practice.service import PracticeService
from sprachapp_mcp.subtlex.service import SubtlexService

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/overview")
def get_overview(session: Annotated[Session, Depends(get_db_session)]) -> dict[str, Any]:
    """Return Anki/lexicon/grammar counts plus practice evaluation summary."""
    anki = AnkiRepository(session).stats()
    subtlex = SubtlexService(session).stats()
    hownet = HownetService(session).stats()
    grammar = GrammarService(session).stats()
    practice = PracticeService(session).overview()
    last = AnkiRepository(session).get_last_successful_sync()
    return {
        **anki,
        **subtlex,
        **hownet,
        **grammar,
        "last_successful_sync": last.finished_at.isoformat()
        if last and last.finished_at
        else None,
        "practice": practice.model_dump(mode="json"),
    }


@router.get("/structures")
def get_structures(
    session: Annotated[Session, Depends(get_db_session)],
    mode: PracticeStatsMode = "all",
    max_hsk_level: Annotated[int | None, Query(ge=1, le=9)] = None,
    min_evaluations: Annotated[int, Query(ge=1)] = 1,
    sort: StructureStatsSort = "normalized_score",
    order: StatsOrder = "asc",
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> dict[str, Any]:
    """Return normalized practice scores aggregated by sentence structure."""
    response = PracticeService(session).structure_stats(
        StructureStatsRequest(
            mode=mode,
            max_hsk_level=max_hsk_level,
            min_evaluations=min_evaluations,
            sort=sort,
            order=order,
            limit=limit,
        )
    )
    return response.model_dump(mode="json")


@router.get("/vocabulary")
def get_vocabulary(
    session: Annotated[Session, Depends(get_db_session)],
    mode: PracticeStatsMode = "all",
    only_known: bool = False,
    min_evaluations: Annotated[int, Query(ge=1)] = 1,
    sort: VocabularyStatsSort = "normalized_score",
    order: StatsOrder = "asc",
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    script: ChineseScript = "simplified",
) -> dict[str, Any]:
    """Return normalized practice scores aggregated by vocabulary item."""
    response = PracticeService(session).vocabulary_stats(
        VocabularyStatsRequest(
            mode=mode,
            only_known=only_known,
            min_evaluations=min_evaluations,
            sort=sort,
            order=order,
            limit=limit,
            script=script,
        )
    )
    return response.model_dump(mode="json")
