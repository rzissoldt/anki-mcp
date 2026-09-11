"""Typed contracts shared by the vocabulary engine and MCP tools."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SamplingStrategy = Literal["reinforcement", "comfort", "challenge", "balanced"]
ChineseScript = Literal["simplified", "traditional"]


class VocabularySlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pos: str = Field(min_length=1)
    count: int = Field(default=1, ge=1, le=20)


class SampleVocabularyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slots: list[VocabularySlot] = Field(min_length=1, max_length=12)
    strategy: SamplingStrategy = "reinforcement"
    min_familiarity: float = Field(default=0.0, ge=0.0, le=1.0)
    max_familiarity: float = Field(default=1.0, ge=0.0, le=1.0)
    seed: int | None = None
    script: ChineseScript = "simplified"

    @model_validator(mode="after")
    def validate_familiarity_range(self) -> SampleVocabularyRequest:
        if self.min_familiarity > self.max_familiarity:
            raise ValueError("min_familiarity must not exceed max_familiarity")
        return self


class VocabularyCandidate(BaseModel):
    word: str
    pinyin: str | None
    meaning: str | None


class SampledSlot(BaseModel):
    pos: str
    candidates: list[VocabularyCandidate]


class SampleVocabularyResponse(BaseModel):
    slots: list[SampledSlot]
    warnings: list[str] = Field(default_factory=list)


class InspectVocabularyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    words: list[str] = Field(min_length=1, max_length=50)
    script: ChineseScript = "simplified"


class VocabularyInspection(BaseModel):
    word: str
    found: bool
    known: bool | None = None
    pinyin: str | None = None
    meanings: list[str] = Field(default_factory=list)
    pos: list[str] = Field(default_factory=list)
    sememes: list[str] = Field(default_factory=list)


class InspectVocabularyResponse(BaseModel):
    words: list[VocabularyInspection]


class FindRelatedVocabularyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seed_words: list[str] = Field(min_length=1, max_length=20)
    only_known: bool = True
    only_seen: bool = True
    strategy: SamplingStrategy = "reinforcement"
    min_familiarity: float = Field(default=0.0, ge=0.0, le=1.0)
    max_familiarity: float = Field(default=1.0, ge=0.0, le=1.0)
    limit: int = Field(default=15, ge=1, le=100)
    script: ChineseScript = "simplified"

    @model_validator(mode="after")
    def validate_familiarity_range(self) -> FindRelatedVocabularyRequest:
        if self.min_familiarity > self.max_familiarity:
            raise ValueError("min_familiarity must not exceed max_familiarity")
        return self


class RelatedVocabularyCandidate(BaseModel):
    word: str
    pinyin: str | None
    meaning: str | None
    pos: list[str]
    shared_sememes: list[str]


class FindRelatedVocabularyResponse(BaseModel):
    seed_words: list[str]
    candidates: list[RelatedVocabularyCandidate]
    warnings: list[str] = Field(default_factory=list)
