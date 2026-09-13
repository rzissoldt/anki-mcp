"""SQLAlchemy ORM models for Anki sync and vocabulary links."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import JSON


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class Word(Base):
    """Canonical word shared by Anki and lexical enrichment sources."""

    __tablename__ = "words"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    simplified: Mapped[str] = mapped_column(String(255), nullable=False)
    traditional: Mapped[str | None] = mapped_column(String(255), nullable=True)
    normalized: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    pinyin: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    anki_links: Mapped[list[AnkiWordLink]] = relationship(back_populates="word")
    subtlex: Mapped[SubtlexEntry | None] = relationship(
        back_populates="word",
        cascade="all, delete-orphan",
        uselist=False,
    )
    senses: Mapped[list[Sense]] = relationship(
        back_populates="word",
        cascade="all, delete-orphan",
    )
    practice_word_scores: Mapped[list[PracticeWordScore]] = relationship(
        back_populates="word",
    )


class AnkiNote(Base):
    __tablename__ = "anki_notes"

    note_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    model_name: Mapped[str] = mapped_column(String(255), nullable=False)
    deck_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    tags_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    fields_json: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    modified_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deleted_from_anki_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Extracted vocabulary fields (nullable if mapping failed)
    chinese: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    meaning: Mapped[str | None] = mapped_column(Text, nullable=True)
    pinyin: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mapping_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    cards: Mapped[list[AnkiCard]] = relationship(
        back_populates="note",
        cascade="all, delete-orphan",
    )
    word_links: Mapped[list[AnkiWordLink]] = relationship(
        back_populates="note",
        cascade="all, delete-orphan",
    )


class AnkiCard(Base):
    __tablename__ = "anki_cards"

    card_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    note_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("anki_notes.note_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    deck_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    queue: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    type: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    due: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ease_factor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reps: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lapses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    left: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    odue: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    odid: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modified_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    synced_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    deleted_from_anki_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    note: Mapped[AnkiNote] = relationship(back_populates="cards")
    word_links: Mapped[list[AnkiWordLink]] = relationship(back_populates="card")


class AnkiWordLink(Base):
    """Links Anki notes/cards to normalized vocabulary entries.

    word_key is retained as a source snapshot while word_id references the
    canonical words table.
    """

    __tablename__ = "anki_word_links"
    __table_args__ = (
        UniqueConstraint("word_key", "note_id", "card_id", name="uq_word_note_card"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    word_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("words.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    word_key: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    note_id: Mapped[int] = mapped_column(
        BigInteger,
        ForeignKey("anki_notes.note_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    card_id: Mapped[int | None] = mapped_column(
        BigInteger,
        ForeignKey("anki_cards.card_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    mapping_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    word: Mapped[Word] = relationship(back_populates="anki_links")
    note: Mapped[AnkiNote] = relationship(back_populates="word_links")
    card: Mapped[AnkiCard | None] = relationship(back_populates="word_links")


class SubtlexEntry(Base):
    """SUBTLEX-CH frequency and part-of-speech enrichment for one word."""

    __tablename__ = "subtlex_entries"

    word_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("words.id", ondelete="CASCADE"),
        primary_key=True,
    )
    word_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
    frequency_per_million: Mapped[float] = mapped_column(Float, nullable=False)
    log_frequency: Mapped[float | None] = mapped_column(Float, nullable=True)
    contextual_diversity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contextual_diversity_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    log_contextual_diversity: Mapped[float | None] = mapped_column(Float, nullable=True)
    frequency_rank: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    frequency_percentile: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    dominant_pos: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    dominant_pos_count: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    dominant_pos_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    pos_counts_json: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)
    pos_distribution_json: Mapped[dict[str, float]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    pinyin: Mapped[str | None] = mapped_column(String(255), nullable=True)
    translations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_row: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    word: Mapped[Word] = relationship(back_populates="subtlex")


class SubtlexImportRun(Base):
    """Audit metadata for a SUBTLEX import attempt."""

    __tablename__ = "subtlex_import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    words_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class Sense(Base):
    """A lexical sense imported from a named semantic source."""

    __tablename__ = "senses"
    __table_args__ = (
        UniqueConstraint("source", "source_sense_id", name="uq_sense_source_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    word_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("words.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_sense_id: Mapped[str] = mapped_column(String(64), nullable=False)
    zh_gloss: Mapped[str] = mapped_column(String(255), nullable=False)
    en_gloss: Mapped[str] = mapped_column(String(255), nullable=False)
    zh_pos: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    en_pos: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    definition: Mapped[str] = mapped_column(Text, nullable=False)
    sentiment: Mapped[str | None] = mapped_column(String(64), nullable=True)
    examples_zh_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    examples_en_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    remarks: Mapped[str | None] = mapped_column(Text, nullable=True)
    sememe_tree_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )

    word: Mapped[Word] = relationship(back_populates="senses")
    sememe_nodes: Mapped[list[SenseSememe]] = relationship(
        back_populates="sense",
        cascade="all, delete-orphan",
        foreign_keys="SenseSememe.sense_id",
    )


class Sememe(Base):
    """A unique bilingual OpenHowNet sememe."""

    __tablename__ = "sememes"
    __table_args__ = (
        UniqueConstraint("name_en", "name_zh", name="uq_sememe_names"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name_en: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name_zh: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    frequency: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    sense_nodes: Mapped[list[SenseSememe]] = relationship(back_populates="sememe")


class SenseSememe(Base):
    """One positioned node in a sense's structured sememe tree."""

    __tablename__ = "sense_sememes"
    __table_args__ = (
        UniqueConstraint("sense_id", "tree_path", name="uq_sense_sememe_tree_path"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sense_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("senses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sememe_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("sememes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    parent_node_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("sense_sememes.id", ondelete="CASCADE"),
        nullable=True,
    )
    role: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    depth: Mapped[int] = mapped_column(Integer, nullable=False)
    tree_path: Mapped[str] = mapped_column(String(255), nullable=False)

    sense: Mapped[Sense] = relationship(
        back_populates="sememe_nodes",
        foreign_keys=[sense_id],
    )
    sememe: Mapped[Sememe] = relationship(back_populates="sense_nodes")
    parent: Mapped[SenseSememe | None] = relationship(
        remote_side=[id],
        foreign_keys=[parent_node_id],
    )


class HownetImportRun(Base):
    """Audit metadata for an OpenHowNet import attempt."""

    __tablename__ = "hownet_import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_signature: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    senses_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    senses_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    senses_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sememes_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    words_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    senses_removed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class GrammarPoint(Base):
    """One HSK syllabus grammar rule (pattern only; no example sentences)."""

    __tablename__ = "grammar_points"
    __table_args__ = (
        UniqueConstraint(
            "hsk_level",
            "category",
            "subcategory",
            "detail",
            "content",
            name="uq_grammar_point_identity",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hsk_level: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    band_label: Mapped[str] = mapped_column(String(16), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    subcategory: Mapped[str] = mapped_column(String(128), nullable=False)
    detail: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    pattern: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    practice_structure_scores: Mapped[list[PracticeStructureScore]] = relationship(
        back_populates="grammar_point",
    )


class GrammarImportRun(Base):
    """Audit metadata for an HSK grammar catalog import."""

    __tablename__ = "grammar_import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    files_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_imported: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows_removed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class PracticeEvaluation(Base):
    """One translation practice evaluation scored by the language agent."""

    __tablename__ = "practice_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    user_response: Mapped[str] = mapped_column(Text, nullable=False)
    structure_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    word_scores: Mapped[list[PracticeWordScore]] = relationship(
        back_populates="evaluation",
        cascade="all, delete-orphan",
    )
    structure_scores: Mapped[list[PracticeStructureScore]] = relationship(
        back_populates="evaluation",
        cascade="all, delete-orphan",
    )


class PracticeWordScore(Base):
    """Per-word understanding score within a practice evaluation."""

    __tablename__ = "practice_word_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evaluation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("practice_evaluations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    surface: Mapped[str] = mapped_column(String(255), nullable=False)
    word_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("words.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    known: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    evaluation: Mapped[PracticeEvaluation] = relationship(back_populates="word_scores")
    word: Mapped[Word | None] = relationship(back_populates="practice_word_scores")


class PracticeStructureScore(Base):
    """Per-grammar-point score linked to a practice evaluation."""

    __tablename__ = "practice_structure_scores"
    __table_args__ = (
        UniqueConstraint(
            "evaluation_id",
            "grammar_point_id",
            name="uq_practice_structure_evaluation_grammar",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evaluation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("practice_evaluations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grammar_point_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("grammar_points.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score: Mapped[int] = mapped_column(Integer, nullable=False)

    evaluation: Mapped[PracticeEvaluation] = relationship(back_populates="structure_scores")
    grammar_point: Mapped[GrammarPoint] = relationship(
        back_populates="practice_structure_scores",
    )


class SyncRun(Base):
    """Metadata for Anki synchronization runs."""

    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    deck_filter: Mapped[str | None] = mapped_column(String(255), nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cards_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    notes_deactivated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cards_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cards_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cards_unchanged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cards_deactivated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mapping_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
