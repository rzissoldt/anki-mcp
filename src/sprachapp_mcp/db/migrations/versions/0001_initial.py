"""Initial Anki sync schema.

Revision ID: 0001_initial
Revises:
Create Date: 2026-09-11 19:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "anki_notes",
        sa.Column("note_id", sa.BigInteger(), nullable=False),
        sa.Column("model_name", sa.String(length=255), nullable=False),
        sa.Column("deck_name", sa.String(length=255), nullable=False),
        sa.Column("tags_json", sa.JSON(), nullable=False),
        sa.Column("fields_json", sa.JSON(), nullable=False),
        sa.Column("modified_at", sa.BigInteger(), nullable=True),
        sa.Column(
            "synced_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("deleted_from_anki_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("chinese", sa.String(length=255), nullable=True),
        sa.Column("meaning", sa.Text(), nullable=True),
        sa.Column("pinyin", sa.String(length=255), nullable=True),
        sa.Column("mapping_error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("note_id"),
    )
    op.create_index("ix_anki_notes_deck_name", "anki_notes", ["deck_name"])
    op.create_index("ix_anki_notes_chinese", "anki_notes", ["chinese"])

    op.create_table(
        "anki_cards",
        sa.Column("card_id", sa.BigInteger(), nullable=False),
        sa.Column("note_id", sa.BigInteger(), nullable=False),
        sa.Column("deck_name", sa.String(length=255), nullable=False),
        sa.Column("queue", sa.Integer(), nullable=False),
        sa.Column("type", sa.Integer(), nullable=False),
        sa.Column("due", sa.Integer(), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("ease_factor", sa.Integer(), nullable=False),
        sa.Column("reps", sa.Integer(), nullable=False),
        sa.Column("lapses", sa.Integer(), nullable=False),
        sa.Column("left", sa.Integer(), nullable=False),
        sa.Column("odue", sa.Integer(), nullable=False),
        sa.Column("odid", sa.Integer(), nullable=False),
        sa.Column("modified_at", sa.BigInteger(), nullable=True),
        sa.Column(
            "synced_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("deleted_from_anki_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["note_id"], ["anki_notes.note_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("card_id"),
    )
    op.create_index("ix_anki_cards_note_id", "anki_cards", ["note_id"])
    op.create_index("ix_anki_cards_deck_name", "anki_cards", ["deck_name"])

    op.create_table(
        "anki_word_links",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("word_id", sa.Integer(), nullable=False),
        sa.Column("word_key", sa.String(length=255), nullable=False),
        sa.Column("note_id", sa.BigInteger(), nullable=False),
        sa.Column("card_id", sa.BigInteger(), nullable=True),
        sa.Column("mapping_confidence", sa.Float(), nullable=False),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["card_id"], ["anki_cards.card_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["note_id"], ["anki_notes.note_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("word_key", "note_id", "card_id", name="uq_word_note_card"),
    )
    op.create_index("ix_anki_word_links_word_id", "anki_word_links", ["word_id"])
    op.create_index("ix_anki_word_links_word_key", "anki_word_links", ["word_key"])
    op.create_index("ix_anki_word_links_note_id", "anki_word_links", ["note_id"])
    op.create_index("ix_anki_word_links_card_id", "anki_word_links", ["card_id"])

    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("deck_filter", sa.String(length=255), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("notes_scanned", sa.Integer(), nullable=False),
        sa.Column("cards_scanned", sa.Integer(), nullable=False),
        sa.Column("notes_new", sa.Integer(), nullable=False),
        sa.Column("notes_updated", sa.Integer(), nullable=False),
        sa.Column("notes_unchanged", sa.Integer(), nullable=False),
        sa.Column("notes_deactivated", sa.Integer(), nullable=False),
        sa.Column("cards_new", sa.Integer(), nullable=False),
        sa.Column("cards_updated", sa.Integer(), nullable=False),
        sa.Column("cards_unchanged", sa.Integer(), nullable=False),
        sa.Column("cards_deactivated", sa.Integer(), nullable=False),
        sa.Column("mapping_errors", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("sync_runs")
    op.drop_index("ix_anki_word_links_card_id", table_name="anki_word_links")
    op.drop_index("ix_anki_word_links_note_id", table_name="anki_word_links")
    op.drop_index("ix_anki_word_links_word_key", table_name="anki_word_links")
    op.drop_index("ix_anki_word_links_word_id", table_name="anki_word_links")
    op.drop_table("anki_word_links")
    op.drop_index("ix_anki_cards_deck_name", table_name="anki_cards")
    op.drop_index("ix_anki_cards_note_id", table_name="anki_cards")
    op.drop_table("anki_cards")
    op.drop_index("ix_anki_notes_chinese", table_name="anki_notes")
    op.drop_index("ix_anki_notes_deck_name", table_name="anki_notes")
    op.drop_table("anki_notes")
