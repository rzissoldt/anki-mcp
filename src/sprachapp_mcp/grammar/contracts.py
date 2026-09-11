"""Typed contracts for HSK grammar structure sampling."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class SampleSentenceStructureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_hsk_level: int = Field(ge=1, le=9)
    count: int = Field(default=3, ge=1, le=5)
    seed: int | None = None
    categories: list[str] | None = Field(default=None, max_length=12)


class SentenceStructure(BaseModel):
    id: int
    hsk_level: int
    band_label: str
    detail: str
    pattern: str
    category: str
    subcategory: str
    content: str
    kind: str


class SampleSentenceStructureResponse(BaseModel):
    structures: list[SentenceStructure]
    max_hsk_level: int
    count: int
    warnings: list[str] = Field(default_factory=list)
