"""Add canonical words and SUBTLEX enrichment.

Revision ID: 0002_words_subtlex
Revises: 0001_initial
Create Date: 2026-09-11 20:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_words_subtlex"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "words",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("simplified", sa.String(length=255), nullable=False),
        sa.Column("traditional", sa.String(length=255), nullable=True),
        sa.Column("normalized", sa.String(length=255), nullable=False),
        sa.Column("pinyin", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("normalized"),
    )
    op.create_index("ix_words_normalized", "words", ["normalized"], unique=True)

    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            INSERT INTO words (id, simplified, normalized)
            SELECT word_id, MIN(word_key), MIN(word_key)
            FROM anki_word_links
            GROUP BY word_id
            """
        )
    )

    with op.batch_alter_table("anki_word_links") as batch_op:
        batch_op.create_foreign_key(
            "fk_anki_word_links_word_id_words",
            "words",
            ["word_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.create_table(
        "subtlex_entries",
        sa.Column("word_id", sa.Integer(), nullable=False),
        sa.Column("word_count", sa.BigInteger(), nullable=False),
        sa.Column("frequency_per_million", sa.Float(), nullable=False),
        sa.Column("log_frequency", sa.Float(), nullable=True),
        sa.Column("contextual_diversity", sa.Integer(), nullable=True),
        sa.Column("contextual_diversity_percent", sa.Float(), nullable=True),
        sa.Column("log_contextual_diversity", sa.Float(), nullable=True),
        sa.Column("frequency_rank", sa.Integer(), nullable=False),
        sa.Column("frequency_percentile", sa.Float(), nullable=False),
        sa.Column("dominant_pos", sa.String(length=32), nullable=True),
        sa.Column("dominant_pos_count", sa.BigInteger(), nullable=True),
        sa.Column("dominant_pos_ratio", sa.Float(), nullable=True),
        sa.Column("pos_counts_json", sa.JSON(), nullable=False),
        sa.Column("pos_distribution_json", sa.JSON(), nullable=False),
        sa.Column("pinyin", sa.String(length=255), nullable=True),
        sa.Column("translations_json", sa.JSON(), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["word_id"], ["words.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("word_id"),
    )
    op.create_index(
        "ix_subtlex_entries_frequency_rank",
        "subtlex_entries",
        ["frequency_rank"],
    )
    op.create_index(
        "ix_subtlex_entries_frequency_percentile",
        "subtlex_entries",
        ["frequency_percentile"],
    )
    op.create_index(
        "ix_subtlex_entries_dominant_pos",
        "subtlex_entries",
        ["dominant_pos"],
    )

    op.create_table(
        "subtlex_import_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("rows_read", sa.Integer(), nullable=False),
        sa.Column("rows_imported", sa.Integer(), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), nullable=False),
        sa.Column("words_created", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_subtlex_import_runs_source_sha256",
        "subtlex_import_runs",
        ["source_sha256"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_subtlex_import_runs_source_sha256",
        table_name="subtlex_import_runs",
    )
    op.drop_table("subtlex_import_runs")
    op.drop_index("ix_subtlex_entries_dominant_pos", table_name="subtlex_entries")
    op.drop_index(
        "ix_subtlex_entries_frequency_percentile",
        table_name="subtlex_entries",
    )
    op.drop_index("ix_subtlex_entries_frequency_rank", table_name="subtlex_entries")
    op.drop_table("subtlex_entries")
    with op.batch_alter_table("anki_word_links") as batch_op:
        batch_op.drop_constraint(
            "fk_anki_word_links_word_id_words",
            type_="foreignkey",
        )
    op.drop_index("ix_words_normalized", table_name="words")
    op.drop_table("words")
