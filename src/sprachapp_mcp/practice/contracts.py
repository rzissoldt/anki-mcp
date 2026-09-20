"""Typed contracts for practice evaluation persistence and stats."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PracticeMode = Literal["recognition", "production"]
PracticeScore = Literal[0, 1, 2]
PracticeStatsMode = Literal["recognition", "production", "all"]
StructureStatsSort = Literal["normalized_score", "evaluation_count", "hsk_level"]
VocabularyStatsSort = Literal["normalized_score", "evaluation_count"]
StatsOrder = Literal["asc", "desc"]
ChineseScript = Literal["simplified", "traditional"]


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


class PracticeOverviewStats(BaseModel):
    """Aggregated practice counters for the overview endpoint."""

    total_evaluations: int
    structures_scored_distinct: int
    words_scored_distinct: int
    last_evaluation_at: datetime | None = None


class StructureStatsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: PracticeStatsMode = "all"
    max_hsk_level: int | None = Field(default=None, ge=1, le=9)
    min_evaluations: int = Field(default=1, ge=1)
    sort: StructureStatsSort = "normalized_score"
    order: StatsOrder = "asc"
    limit: int = Field(default=100, ge=1, le=1000)


class StructureStatItem(BaseModel):
    grammar_point_id: int
    pattern: str
    hsk_level: int
    category: str
    evaluation_count: int
    total_points: int
    normalized_score: float
    hint_de: str | None = None
    category_de: str | None = None
    subcategory_de: str | None = None


class StructureStatsResponse(BaseModel):
    structures: list[StructureStatItem]


class VocabularyStatsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: PracticeStatsMode = "all"
    only_known: bool = False
    min_evaluations: int = Field(default=1, ge=1)
    sort: VocabularyStatsSort = "normalized_score"
    order: StatsOrder = "asc"
    limit: int = Field(default=100, ge=1, le=1000)
    script: ChineseScript = "simplified"


class VocabularyStatItem(BaseModel):
    word_id: int | None
    word: str
    pinyin: str | None
    known: bool
    evaluation_count: int
    total_points: int
    normalized_score: float


class VocabularyStatsResponse(BaseModel):
    words: list[VocabularyStatItem]
