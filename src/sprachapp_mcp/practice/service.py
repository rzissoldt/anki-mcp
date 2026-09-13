"""Persist agent-scored translation practice evaluations."""

from __future__ import annotations

from sqlalchemy import select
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
from sprachapp_mcp.practice.contracts import (
    RecordPracticeEvaluationRequest,
    RecordPracticeEvaluationResponse,
)
from sprachapp_mcp.vocabulary.script import to_simplified


class PracticeService:
    """Resolve Anki vocabulary and store production/recognition practice scores."""

    def __init__(self, session: Session) -> None:
        self.session = session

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
