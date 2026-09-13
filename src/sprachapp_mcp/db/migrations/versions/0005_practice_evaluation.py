"""Add practice evaluation tables for production/recognition scores.

Revision ID: 0005_practice_evaluation
Revises: 0004_hsk_grammar
Create Date: 2026-09-12 00:15:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_practice_evaluation"
down_revision: str | Sequence[str] | None = "0004_hsk_grammar"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "practice_evaluations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("source_text", sa.Text(), nullable=False),
        sa.Column("user_response", sa.Text(), nullable=False),
        sa.Column("structure_score", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_practice_evaluations_mode", "practice_evaluations", ["mode"])
    op.create_index(
        "ix_practice_evaluations_created_at",
        "practice_evaluations",
        ["created_at"],
    )

    op.create_table(
        "practice_word_scores",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evaluation_id", sa.Integer(), nullable=False),
        sa.Column("surface", sa.String(length=255), nullable=False),
        sa.Column("word_id", sa.Integer(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("known", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["practice_evaluations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["word_id"],
            ["words.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_practice_word_scores_evaluation_id",
        "practice_word_scores",
        ["evaluation_id"],
    )
    op.create_index(
        "ix_practice_word_scores_word_id",
        "practice_word_scores",
        ["word_id"],
    )

    op.create_table(
        "practice_structure_scores",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evaluation_id", sa.Integer(), nullable=False),
        sa.Column("grammar_point_id", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["practice_evaluations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["grammar_point_id"],
            ["grammar_points.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "evaluation_id",
            "grammar_point_id",
            name="uq_practice_structure_evaluation_grammar",
        ),
    )
    op.create_index(
        "ix_practice_structure_scores_evaluation_id",
        "practice_structure_scores",
        ["evaluation_id"],
    )
    op.create_index(
        "ix_practice_structure_scores_grammar_point_id",
        "practice_structure_scores",
        ["grammar_point_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_practice_structure_scores_grammar_point_id",
        table_name="practice_structure_scores",
    )
    op.drop_index(
        "ix_practice_structure_scores_evaluation_id",
        table_name="practice_structure_scores",
    )
    op.drop_table("practice_structure_scores")
    op.drop_index("ix_practice_word_scores_word_id", table_name="practice_word_scores")
    op.drop_index(
        "ix_practice_word_scores_evaluation_id",
        table_name="practice_word_scores",
    )
    op.drop_table("practice_word_scores")
    op.drop_index("ix_practice_evaluations_created_at", table_name="practice_evaluations")
    op.drop_index("ix_practice_evaluations_mode", table_name="practice_evaluations")
    op.drop_table("practice_evaluations")
