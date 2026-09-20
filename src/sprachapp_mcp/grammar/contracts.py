"""Typed contracts for HSK grammar structure sampling."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StructureRole = Literal["core", "focus"]
StructureFamily = Literal[
    "predicate",
    "shi_you",
    "question",
    "aspect",
    "existence",
    "serial",
    "ba",
    "bei",
    "bi",
    "shi_de",
    "pivotal",
    "compound",
    "fixed_pattern",
    "fixed_phrase",
    "numbers_time",
    "discourse",
]


class SampleSentenceStructureRequest(BaseModel):
    """Legacy mixed-pool request (kept for internal tests during migration)."""

    model_config = ConfigDict(extra="forbid")

    max_hsk_level: int = Field(ge=1, le=9)
    count: int = Field(default=3, ge=1, le=5)
    seed: int | None = None
    categories: list[str] | None = Field(default=None, max_length=12)
    ids: list[int] | None = Field(default=None, max_length=200)


class SampleFrameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_hsk_level: int = Field(ge=1, le=9)
    count: int = Field(default=2, ge=1, le=5)
    seed: int | None = None
    ids: list[int] | None = Field(default=None, max_length=200)


class SampleFocusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_hsk_level: int = Field(ge=1, le=9)
    count: int = Field(default=1, ge=1, le=5)
    seed: int | None = None
    ids: list[int] | None = Field(default=None, max_length=200)


class SentenceStructure(BaseModel):
    id: int
    hsk_level: int
    pattern: str
    category: str
    role: StructureRole | None = None
    family: StructureFamily | None = None


class SampleSentenceStructureResponse(BaseModel):
    structures: list[SentenceStructure]
    warnings: list[str] = Field(default_factory=list)


class ListStructuresRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_hsk_level: int | None = Field(default=None, ge=1, le=9)


class ListedSentenceStructure(BaseModel):
    id: int
    hsk_level: int
    band_label: str
    pattern: str
    category: str
    subcategory: str
    detail: str
    hint_de: str | None = None
    category_de: str | None = None
    subcategory_de: str | None = None
    role: StructureRole | None = None
    family: StructureFamily | None = None


class ListStructuresResponse(BaseModel):
    structures: list[ListedSentenceStructure]
