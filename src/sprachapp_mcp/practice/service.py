"""Persist and aggregate agent-scored translation practice evaluations."""

from __future__ import annotations

from typing import Any

from sqlalchemy import String, case, cast, func, literal, select
from sqlalchemy.orm import Session, selectinload

from sprachapp_mcp.anki.mapping import normalize_chinese
from sprachapp_mcp.db.models import (
    AnkiWordLink,
    GrammarPoint,
    PracticeEvaluation,
    PracticeStructureScore,
    PracticeWordScore,
    Word,
)
from sprachapp_mcp.grammar.hints import GrammarHintsOverlay, default_grammar_hints
from sprachapp_mcp.practice.contracts import (
    PracticeOverviewStats,
    RecordPracticeEvaluationRequest,
    RecordPracticeEvaluationResponse,
    StructureStatItem,
    StructureStatsRequest,
    StructureStatsResponse,
    VocabularyStatItem,
    VocabularyStatsRequest,
    VocabularyStatsResponse,
)
from sprachapp_mcp.vocabulary.script import render_word, to_simplified


def _normalized_score(total_points: int, evaluation_count: int) -> float:
    if evaluation_count <= 0:
        return 0.0
    return total_points / (evaluation_count * 2)


def _order(expr: Any, order: str) -> Any:
    return expr.asc() if order == "asc" else expr.desc()


class PracticeService:
    """Resolve Anki vocabulary and store/query production/recognition practice scores."""

    def __init__(
        self,
        session: Session,
        hints: GrammarHintsOverlay | None = None,
    ) -> None:
        self.session = session
        self.hints = hints if hints is not None else default_grammar_hints()

    def record(
        self,
        request: RecordPracticeEvaluationRequest,
    ) -> RecordPracticeEvaluationResponse:
        warnings: list[str] = []
        normalized_values = [normalize_chinese(item.word) for item in request.word_scores]
        lookup_values = {
            key for value in normalized_values for key in (value, to_simplified(value)) if key
        }
        words = self._load_words(sorted(lookup_values))
        by_normalized = {
            key: word for word in words for key in (word.normalized, to_simplified(word.normalized))
        }

        evaluation = PracticeEvaluation(
            mode=request.mode,
            source_text=request.source_text,
            user_response=request.user_response,
            structure_score=request.structure_score,
        )
        self.session.add(evaluation)
        self.session.flush()

        unmatched: list[str] = []
        for item, normalized in zip(request.word_scores, normalized_values, strict=True):
            word = by_normalized.get(normalized) or by_normalized.get(to_simplified(normalized))
            known = bool(word is not None and self._active_links(word))
            self.session.add(
                PracticeWordScore(
                    evaluation_id=evaluation.id,
                    surface=item.word,
                    word_id=word.id if word is not None else None,
                    score=item.score,
                    known=known,
                )
            )
            if word is None:
                unmatched.append(item.word)

        if request.grammar_point_ids:
            unique_ids = list(dict.fromkeys(request.grammar_point_ids))
            points = {
                point.id: point
                for point in self.session.scalars(
                    select(GrammarPoint).where(GrammarPoint.id.in_(unique_ids))
                )
            }
            missing = [point_id for point_id in unique_ids if point_id not in points]
            if missing:
                warnings.append(
                    "Unknown grammar_point_ids ignored: "
                    + ", ".join(str(point_id) for point_id in missing)
                )
            if request.structure_score is not None:
                for point_id in unique_ids:
                    point = points.get(point_id)
                    if point is None:
                        continue
                    self.session.add(
                        PracticeStructureScore(
                            evaluation_id=evaluation.id,
                            grammar_point_id=point.id,
                            score=request.structure_score,
                        )
                    )
            elif points:
                warnings.append(
                    "grammar_point_ids were provided without structure_score; "
                    "structure links were not stored."
                )
        elif request.structure_score is not None:
            warnings.append(
                "structure_score was provided without grammar_point_ids; "
                "only the evaluation-level score was stored."
            )

        self.session.flush()
        return RecordPracticeEvaluationResponse(
            evaluation_id=evaluation.id,
            unmatched=unmatched,
            warnings=warnings,
        )

    def overview(self) -> PracticeOverviewStats:
        total_evaluations = int(
            self.session.scalar(select(func.count(PracticeEvaluation.id))) or 0
        )
        structures_scored_distinct = int(
            self.session.scalar(
                select(func.count(func.distinct(PracticeStructureScore.grammar_point_id)))
            )
            or 0
        )
        words_with_id = int(
            self.session.scalar(
                select(func.count(func.distinct(PracticeWordScore.word_id))).where(
                    PracticeWordScore.word_id.is_not(None)
                )
            )
            or 0
        )
        unmatched_surfaces = int(
            self.session.scalar(
                select(func.count(func.distinct(PracticeWordScore.surface))).where(
                    PracticeWordScore.word_id.is_(None)
                )
            )
            or 0
        )
        last_evaluation_at = self.session.scalar(select(func.max(PracticeEvaluation.created_at)))
        return PracticeOverviewStats(
            total_evaluations=total_evaluations,
            structures_scored_distinct=structures_scored_distinct,
            words_scored_distinct=words_with_id + unmatched_surfaces,
            last_evaluation_at=last_evaluation_at,
        )

    def structure_stats(self, request: StructureStatsRequest) -> StructureStatsResponse:
        evaluation_count = func.count(PracticeStructureScore.id)
        total_points = func.coalesce(func.sum(PracticeStructureScore.score), 0)
        normalized = (total_points * 1.0 / (evaluation_count * 2)).label("normalized_score")
        stmt = (
            select(
                GrammarPoint.id,
                GrammarPoint.pattern,
                GrammarPoint.hsk_level,
                GrammarPoint.category,
                GrammarPoint.subcategory,
                GrammarPoint.detail,
                GrammarPoint.content,
                evaluation_count.label("evaluation_count"),
                total_points.label("total_points"),
                normalized,
            )
            .join(
                PracticeStructureScore,
                PracticeStructureScore.grammar_point_id == GrammarPoint.id,
            )
            .join(
                PracticeEvaluation,
                PracticeEvaluation.id == PracticeStructureScore.evaluation_id,
            )
            .group_by(
                GrammarPoint.id,
                GrammarPoint.pattern,
                GrammarPoint.hsk_level,
                GrammarPoint.category,
                GrammarPoint.subcategory,
                GrammarPoint.detail,
                GrammarPoint.content,
            )
            .having(evaluation_count >= request.min_evaluations)
        )
        if request.mode != "all":
            stmt = stmt.where(PracticeEvaluation.mode == request.mode)
        if request.max_hsk_level is not None:
            stmt = stmt.where(GrammarPoint.hsk_level <= request.max_hsk_level)

        sort_map: dict[str, Any] = {
            "normalized_score": normalized,
            "evaluation_count": evaluation_count,
            "hsk_level": GrammarPoint.hsk_level,
        }
        stmt = stmt.order_by(_order(sort_map[request.sort], request.order))
        stmt = stmt.limit(request.limit)

        items: list[StructureStatItem] = []
        for row in self.session.execute(stmt):
            count = int(row.evaluation_count)
            points = int(row.total_points)
            labels = self.hints.labels_for(
                hsk_level=int(row.hsk_level),
                category=row.category,
                subcategory=row.subcategory,
                detail=row.detail,
                content=row.content,
            )
            items.append(
                StructureStatItem(
                    grammar_point_id=int(row.id),
                    pattern=row.pattern,
                    hsk_level=int(row.hsk_level),
                    category=row.category,
                    evaluation_count=count,
                    total_points=points,
                    normalized_score=_normalized_score(points, count),
                    hint_de=labels.hint_de,
                    category_de=labels.category_de,
                    subcategory_de=labels.subcategory_de,
                )
            )
        return StructureStatsResponse(structures=items)

    def vocabulary_stats(self, request: VocabularyStatsRequest) -> VocabularyStatsResponse:
        # Keep lexicon matches and unmatched surfaces as separate buckets.
        # SQLite has no concat() function; || works on SQLite and PostgreSQL.
        group_expr = case(
            (
                PracticeWordScore.word_id.is_not(None),
                literal("id:").op("||")(cast(PracticeWordScore.word_id, String)),
            ),
            else_=literal("surface:").op("||")(PracticeWordScore.surface),
        )

        evaluation_count = func.count(PracticeWordScore.id)
        total_points = func.coalesce(func.sum(PracticeWordScore.score), 0)
        known_any = func.max(case((PracticeWordScore.known.is_(True), 1), else_=0))
        normalized = (total_points * 1.0 / (evaluation_count * 2)).label("normalized_score")

        stmt = (
            select(
                group_expr.label("group_key"),
                func.max(PracticeWordScore.word_id).label("word_id"),
                func.max(PracticeWordScore.surface).label("surface"),
                evaluation_count.label("evaluation_count"),
                total_points.label("total_points"),
                known_any.label("known_any"),
                normalized,
            )
            .join(
                PracticeEvaluation,
                PracticeEvaluation.id == PracticeWordScore.evaluation_id,
            )
            .group_by(group_expr)
            .having(evaluation_count >= request.min_evaluations)
        )
        if request.mode != "all":
            stmt = stmt.where(PracticeEvaluation.mode == request.mode)
        if request.only_known:
            stmt = stmt.having(known_any >= 1)

        sort_map: dict[str, Any] = {
            "normalized_score": normalized,
            "evaluation_count": evaluation_count,
        }
        stmt = stmt.order_by(_order(sort_map[request.sort], request.order))
        stmt = stmt.limit(request.limit)

        rows = list(self.session.execute(stmt))
        word_ids = [int(row.word_id) for row in rows if row.word_id is not None]
        words_by_id: dict[int, Word] = {}
        if word_ids:
            words_by_id = {
                word.id: word
                for word in self.session.scalars(select(Word).where(Word.id.in_(word_ids)))
            }

        items: list[VocabularyStatItem] = []
        for row in rows:
            count = int(row.evaluation_count)
            points = int(row.total_points)
            word_id = int(row.word_id) if row.word_id is not None else None
            word_obj = words_by_id.get(word_id) if word_id is not None else None
            if word_obj is not None:
                display = render_word(word_obj, request.script)
                pinyin = word_obj.pinyin
            else:
                display = row.surface
                pinyin = None
            items.append(
                VocabularyStatItem(
                    word_id=word_id,
                    word=display,
                    pinyin=pinyin,
                    known=bool(row.known_any),
                    evaluation_count=count,
                    total_points=points,
                    normalized_score=_normalized_score(points, count),
                )
            )
        return VocabularyStatsResponse(words=items)

    def _load_words(self, normalized_values: list[str]) -> list[Word]:
        if not normalized_values:
            return []
        stmt = (
            select(Word)
            .where(Word.normalized.in_(normalized_values))
            .options(
                selectinload(Word.anki_links).selectinload(AnkiWordLink.note),
                selectinload(Word.anki_links).selectinload(AnkiWordLink.card),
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
