"""Sample HSK grammar structures for agent sentence planning."""

from __future__ import annotations

import random

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.errors import GrammarUnavailableError
from sprachapp_mcp.grammar.contracts import (
    SampleSentenceStructureRequest,
    SampleSentenceStructureResponse,
    SentenceStructure,
)

STRUCTURE_KIND = "structure"


class GrammarService:
    """Offline sampling over imported HSK grammar rules."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def sample(self, request: SampleSentenceStructureRequest) -> SampleSentenceStructureResponse:
        stmt = select(GrammarPoint).where(
            GrammarPoint.kind == STRUCTURE_KIND,
            GrammarPoint.hsk_level <= request.max_hsk_level,
        )
        if request.categories:
            stmt = stmt.where(GrammarPoint.category.in_(request.categories))

        pool = list(self.session.scalars(stmt).all())
        if not pool:
            raise GrammarUnavailableError(
                "No HSK grammar structures available at or below the requested level. "
                "Import the vendored catalog with `sprachapp hsk-grammar import`."
            )

        rng = random.Random(request.seed)
        warnings: list[str] = []
        take = min(request.count, len(pool))
        if take < request.count:
            warnings.append(
                f"Only {take} structure(s) available at or below HSK {request.max_hsk_level}."
            )
        chosen = rng.sample(pool, k=take)
        structures = [
            SentenceStructure(
                id=point.id,
                hsk_level=point.hsk_level,
                band_label=point.band_label,
                detail=point.detail,
                pattern=point.pattern,
                category=point.category,
                subcategory=point.subcategory,
                content=point.content,
                kind=point.kind,
            )
            for point in chosen
        ]
        return SampleSentenceStructureResponse(
            structures=structures,
            max_hsk_level=request.max_hsk_level,
            count=request.count,
            warnings=warnings,
        )

    def stats(self) -> dict[str, int]:
        total = int(self.session.scalar(select(func.count(GrammarPoint.id))) or 0)
        structures = int(
            self.session.scalar(
                select(func.count(GrammarPoint.id)).where(GrammarPoint.kind == STRUCTURE_KIND)
            )
            or 0
        )
        return {
            "grammar_points": total,
            "grammar_structures": structures,
        }
