"""stdio MCP server exposing the personalized local vocabulary engine."""

from __future__ import annotations

import json
from threading import Lock
from typing import Any, cast

from mcp.server import MCPServer
from mcp_types import CallToolResult, TextContent
from sqlalchemy.exc import SQLAlchemyError

from sprachapp_mcp.config import get_settings
from sprachapp_mcp.db.schema import create_all, upgrade_head
from sprachapp_mcp.db.session import init_db, session_scope
from sprachapp_mcp.errors import SprachAppError
from sprachapp_mcp.grammar.contracts import SampleSentenceStructureRequest
from sprachapp_mcp.grammar.service import GrammarService
from sprachapp_mcp.vocabulary.contracts import (
    ChineseScript,
    FindRelatedVocabularyRequest,
    InspectVocabularyRequest,
    SampleVocabularyRequest,
    SamplingStrategy,
    VocabularySlot,
)
from sprachapp_mcp.vocabulary.service import VocabularyService

mcp = MCPServer(
    "SprachApp Vocabulary",
    instructions=(
        "Per user request that needs a practice sentence: call "
        "sample_sentence_structure at most once (user max HSK, default count=3), "
        "then sample_vocabulary at most once with the POS slots you need. "
        "Grammar points are often atomic—compose a coherent plan from the "
        "returned rules, then derive POS slots yourself. After that, write the "
        "sentence immediately. Do not resample with different seeds/strategies "
        "because the draws feel awkward; use 1–3 returned words and everyday "
        "function words if needed. find_related_vocabulary only when semantic "
        "expansion is useful (at most once). inspect_vocabulary only as a "
        "fallback for ambiguity or missing lexical info (at most once). Stay "
        "within max HSK. Tool results include both content (JSON text) and "
        "structuredContent; read either. An empty content array does not mean "
        "no hits."
    ),

)

_initialized = False
_initialization_lock = Lock()


def _ensure_initialized() -> None:
    global _initialized
    if _initialized:
        return
    with _initialization_lock:
        if _initialized:
            return
        settings = get_settings()
        init_db(settings)
        try:
            upgrade_head(settings.database_url)
        except Exception:
            create_all(init_db(settings))
        _initialized = True


def _error_payload(exc: Exception) -> dict[str, object]:
    if isinstance(exc, SprachAppError):
        return {"error": exc.to_dict()}
    return {
        "error": {
            "error": "DATABASE_ERROR",
            "message": "The local vocabulary database could not be queried.",
        }
    }


def _tool_result(payload: dict[str, Any]) -> dict[str, Any]:
    """Return payload as structuredContent and as JSON text in content.

    Many MCP clients/models only surface ``content``. Leaving it empty makes
    successful tool calls look empty even when structuredContent is populated.
    """
    return cast(
        dict[str, Any],
        CallToolResult(
            content=[
                TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))
            ],
            structured_content=payload,
        ),
    )


@mcp.tool()
def sample_sentence_structure(
    max_hsk_level: int,
    count: int = 3,
    seed: int | None = None,
    categories: list[str] | None = None,
) -> dict[str, Any]:
    """Sample HSK syllabus grammar rules at or below max_hsk_level for sentence planning."""
    try:
        request = SampleSentenceStructureRequest(
            max_hsk_level=max_hsk_level,
            count=count,
            seed=seed,
            categories=categories,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = GrammarService(session).sample(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


@mcp.tool()
def sample_vocabulary(
    slots: list[VocabularySlot],
    strategy: SamplingStrategy = "reinforcement",
    min_familiarity: float = 0.0,
    max_familiarity: float = 1.0,
    seed: int | None = None,
    script: ChineseScript = "simplified",
) -> dict[str, Any]:
    """Draw Anki words for POS slots in Simplified or Traditional Chinese."""
    try:
        request = SampleVocabularyRequest(
            slots=slots,
            strategy=strategy,
            min_familiarity=min_familiarity,
            max_familiarity=max_familiarity,
            seed=seed,
            script=script,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = VocabularyService(session).sample(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


@mcp.tool()
def inspect_vocabulary(
    words: list[str],
    script: ChineseScript = "simplified",
) -> dict[str, Any]:
    """Resolve ambiguity or missing lexical details for Chinese words."""
    try:
        _ensure_initialized()
        with session_scope() as session:
            response = VocabularyService(session).inspect(
                InspectVocabularyRequest(words=words, script=script)
            )
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


@mcp.tool()
def find_related_vocabulary(
    seed_words: list[str],
    only_known: bool = True,
    only_seen: bool = True,
    strategy: SamplingStrategy = "reinforcement",
    min_familiarity: float = 0.0,
    max_familiarity: float = 1.0,
    limit: int = 15,
    script: ChineseScript = "simplified",
) -> dict[str, Any]:
    """Optionally find semantic neighbors after sampling vocabulary."""
    try:
        request = FindRelatedVocabularyRequest(
            seed_words=seed_words,
            only_known=only_known,
            only_seen=only_seen,
            strategy=strategy,
            min_familiarity=min_familiarity,
            max_familiarity=max_familiarity,
            limit=limit,
            script=script,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = VocabularyService(session).find_related(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


def main() -> None:
    """Run the local MCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
