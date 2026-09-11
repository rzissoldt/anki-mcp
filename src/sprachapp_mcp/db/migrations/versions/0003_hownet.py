"""Add local OpenHowNet senses and sememes.

Revision ID: 0003_hownet
Revises: 0002_words_subtlex
Create Date: 2026-09-11 20:20:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_hownet"
down_revision: str | Sequence[str] | None = "0002_words_subtlex"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "senses",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("word_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("source_sense_id", sa.String(length=64), nullable=False),
        sa.Column("zh_gloss", sa.String(length=255), nullable=False),
        sa.Column("en_gloss", sa.String(length=255), nullable=False),
        sa.Column("zh_pos", sa.String(length=64), nullable=True),
        sa.Column("en_pos", sa.String(length=64), nullable=True),
        sa.Column("definition", sa.Text(), nullable=False),
        sa.Column("sentiment", sa.String(length=64), nullable=True),
        sa.Column("examples_zh_json", sa.JSON(), nullable=False),
        sa.Column("examples_en_json", sa.JSON(), nullable=False),
        sa.Column("remarks", sa.Text(), nullable=True),
        sa.Column("sememe_tree_json", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["word_id"], ["words.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source", "source_sense_id", name="uq_sense_source_id"),
    )
    op.create_index("ix_senses_word_id", "senses", ["word_id"])
    op.create_index("ix_senses_source", "senses", ["source"])
    op.create_index("ix_senses_zh_pos", "senses", ["zh_pos"])
    op.create_index("ix_senses_en_pos", "senses", ["en_pos"])

    op.create_table(
        "sememes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name_en", sa.String(length=255), nullable=False),
        sa.Column("name_zh", sa.String(length=255), nullable=False),
        sa.Column("frequency", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name_en", "name_zh", name="uq_sememe_names"),
    )
    op.create_index("ix_sememes_name_en", "sememes", ["name_en"])
    op.create_index("ix_sememes_name_zh", "sememes", ["name_zh"])

    op.create_table(
        "sense_sememes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sense_id", sa.Integer(), nullable=False),
        sa.Column("sememe_id", sa.Integer(), nullable=False),
        sa.Column("parent_node_id", sa.Integer(), nullable=True),
        sa.Column("role", sa.String(length=255), nullable=True),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("tree_path", sa.String(length=255), nullable=False),
        sa.ForeignKeyConstraint(["parent_node_id"], ["sense_sememes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["sememe_id"], ["sememes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sense_id"], ["senses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sense_id", "tree_path", name="uq_sense_sememe_tree_path"),
    )
    op.create_index("ix_sense_sememes_sense_id", "sense_sememes", ["sense_id"])
    op.create_index("ix_sense_sememes_sememe_id", "sense_sememes", ["sememe_id"])
    op.create_index("ix_sense_sememes_role", "sense_sememes", ["role"])

    op.create_table(
        "hownet_import_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source_signature", sa.String(length=64), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("senses_read", sa.Integer(), nullable=False),
        sa.Column("senses_imported", sa.Integer(), nullable=False),
        sa.Column("senses_rejected", sa.Integer(), nullable=False),
        sa.Column("sememes_imported", sa.Integer(), nullable=False),
        sa.Column("words_created", sa.Integer(), nullable=False),
        sa.Column("senses_removed", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_hownet_import_runs_source_signature",
        "hownet_import_runs",
        ["source_signature"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_hownet_import_runs_source_signature",
        table_name="hownet_import_runs",
    )
    op.drop_table("hownet_import_runs")
    op.drop_index("ix_sense_sememes_role", table_name="sense_sememes")
    op.drop_index("ix_sense_sememes_sememe_id", table_name="sense_sememes")
    op.drop_index("ix_sense_sememes_sense_id", table_name="sense_sememes")
    op.drop_table("sense_sememes")
    op.drop_index("ix_sememes_name_zh", table_name="sememes")
    op.drop_index("ix_sememes_name_en", table_name="sememes")
    op.drop_table("sememes")
    op.drop_index("ix_senses_en_pos", table_name="senses")
    op.drop_index("ix_senses_zh_pos", table_name="senses")
    op.drop_index("ix_senses_source", table_name="senses")
    op.drop_index("ix_senses_word_id", table_name="senses")
    op.drop_table("senses")
