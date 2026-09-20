"""stdio MCP server exposing the personalized local vocabulary engine."""

from __future__ import annotations

from threading import Lock, Thread
from typing import Any

from mcp.server import MCPServer
from sqlalchemy.exc import SQLAlchemyError

from sprachapp_mcp.config import get_settings
from sprachapp_mcp.db.schema import create_all, upgrade_head
from sprachapp_mcp.db.session import init_db, session_scope
from sprachapp_mcp.errors import SprachAppError
from sprachapp_mcp.grammar.contracts import SampleFocusRequest, SampleFrameRequest
from sprachapp_mcp.grammar.service import GrammarService
from sprachapp_mcp.practice.contracts import (
    PracticeMode,
    PracticeScore,
    RecordPracticeEvaluationRequest,
    WordScoreInput,
)
from sprachapp_mcp.practice.service import PracticeService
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
        "sample_sentence_frame at most once (user max HSK, default count=2) for "
        "everyday scaffolding, then optionally sample_focus_structure at most "
        "once (default count=1) when the sentence should carry one pedagogical "
        "focus structure. Then sample_vocabulary at most once with the POS slots "
        "you need. Grammar points are often atomic—compose a coherent plan from "
        "the returned rules, then derive POS slots yourself. After that, write "
        "the sentence immediately. Do not resample with different seeds/strategies "
        "because the draws feel awkward; use 1–3 returned words and everyday "
        "function words if needed. find_related_vocabulary only when semantic "
        "expansion is useful (at most once). inspect_vocabulary only as a "
        "fallback for ambiguity or missing lexical info (at most once). After "
        "the user submits a translation, call record_practice_evaluation once: "
        "mode=recognition for Chinese→German/English, mode=production for "
        "German/English→Chinese; segment the Chinese words yourself; score each "
        "word and the sentence structure as 0=poor, 1=fair, 2=good; pass "
        "grammar_point_ids from the sampled structures when available. Stay "
        "within max HSK."
    ),
)

_initialized = False
_initialization_lock = Lock()


def _warm_sampling_cache() -> None:
    """Build the sampling index in the background so sample_vocabulary is warm."""
    try:
        with session_scope() as session:
            VocabularyService(session).get_or_build_sampling_index()
    except Exception:
        # Warmup failures are non-fatal; the next sample() rebuilds on demand.
        return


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
        Thread(target=_warm_sampling_cache, name="sampling-cache-warmup", daemon=True).start()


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
    """Compact payload for unstructured MCP content (JSON text only)."""
    compact = dict(payload)
    for key in ("warnings", "unmatched"):
        if not compact.get(key):
            compact.pop(key, None)
    return compact


@mcp.tool(structured_output=False)
def sample_sentence_frame(
    max_hsk_level: int,
    count: int = 2,
    seed: int | None = None,
    ids: list[int] | None = None,
) -> dict[str, Any]:
    """Sample core sentence-frame grammar rules (是/了/吗/SVO …) for planning."""
    try:
        request = SampleFrameRequest(
            max_hsk_level=max_hsk_level,
            count=count,
            seed=seed,
            ids=ids,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = GrammarService(session).sample_frame(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


@mcp.tool(structured_output=False)
def sample_focus_structure(
    max_hsk_level: int,
    count: int = 1,
    seed: int | None = None,
    ids: list[int] | None = None,
) -> dict[str, Any]:
    """Sample one focus grammar structure (把/被/比/复句 …), family-stratified."""
    try:
        request = SampleFocusRequest(
            max_hsk_level=max_hsk_level,
            count=count,
            seed=seed,
            ids=ids,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = GrammarService(session).sample_focus(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


@mcp.tool(structured_output=False)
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


@mcp.tool(structured_output=False)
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


@mcp.tool(structured_output=False)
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


@mcp.tool(structured_output=False)
def record_practice_evaluation(
    mode: PracticeMode,
    source_text: str,
    user_response: str,
    word_scores: list[WordScoreInput],
    structure_score: PracticeScore | None = None,
    grammar_point_ids: list[int] | None = None,
) -> dict[str, Any]:
    """Store agent word/structure scores for a recognition or production translation."""
    try:
        request = RecordPracticeEvaluationRequest(
            mode=mode,
            source_text=source_text,
            user_response=user_response,
            word_scores=word_scores,
            structure_score=structure_score,
            grammar_point_ids=grammar_point_ids,
        )
        _ensure_initialized()
        with session_scope() as session:
            response = PracticeService(session).record(request)
        return _tool_result(response.model_dump(exclude_none=True))
    except (SprachAppError, SQLAlchemyError) as exc:
        return _error_payload(exc)


def main() -> None:
    """Run the local MCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
