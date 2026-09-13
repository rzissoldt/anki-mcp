"""Typed contracts for practice evaluation persistence."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PracticeMode = Literal["recognition", "production"]
PracticeScore = Literal[0, 1, 2]


class WordScoreInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    word: str = Field(min_length=1, max_length=255)
    score: PracticeScore


class RecordPracticeEvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: PracticeMode
    source_text: str = Field(min_length=1)
    user_response: str = Field(min_length=1)
    word_scores: list[WordScoreInput] = Field(min_length=1, max_length=50)
    structure_score: PracticeScore | None = None
    grammar_point_ids: list[int] | None = Field(default=None, max_length=12)


class RecordPracticeEvaluationResponse(BaseModel):
    """Compact MCP ack; full score rows live only in the database."""

    evaluation_id: int
    unmatched: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
