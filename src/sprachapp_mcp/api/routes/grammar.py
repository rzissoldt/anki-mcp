"""HTTP routes for the HSK grammar structure catalog."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from sprachapp_mcp.api.deps import get_db_session
from sprachapp_mcp.grammar.contracts import ListStructuresRequest
from sprachapp_mcp.grammar.service import GrammarService

router = APIRouter(prefix="/api/grammar", tags=["grammar"])


@router.get("/structures")
def get_structures(
    session: Annotated[Session, Depends(get_db_session)],
    max_hsk_level: Annotated[int | None, Query(ge=1, le=9)] = None,
) -> dict[str, Any]:
    """Return the full HSK structure catalog (same IDs as grammar_points.id)."""
    response = GrammarService(session).list_structures(
        ListStructuresRequest(max_hsk_level=max_hsk_level)
    )
    return response.model_dump(mode="json")
