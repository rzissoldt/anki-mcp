"""Add HSK grammar points catalog.

Revision ID: 0004_hsk_grammar
Revises: 0003_hownet
Create Date: 2026-09-11 21:35:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_hsk_grammar"
down_revision: str | Sequence[str] | None = "0003_hownet"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "grammar_points",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("hsk_level", sa.Integer(), nullable=False),
        sa.Column("band_label", sa.String(length=16), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("subcategory", sa.String(length=128), nullable=False),
        sa.Column("detail", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("pattern", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "hsk_level",
            "category",
            "subcategory",
            "detail",
            "content",
            name="uq_grammar_point_identity",
        ),
    )
    op.create_index("ix_grammar_points_hsk_level", "grammar_points", ["hsk_level"])
    op.create_index("ix_grammar_points_kind", "grammar_points", ["kind"])
    op.create_index("ix_grammar_points_category", "grammar_points", ["category"])
    op.create_index("ix_grammar_points_source_sha256", "grammar_points", ["source_sha256"])

    op.create_table(
        "grammar_import_runs",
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
        sa.Column("files_read", sa.Integer(), nullable=False),
        sa.Column("rows_read", sa.Integer(), nullable=False),
        sa.Column("rows_imported", sa.Integer(), nullable=False),
        sa.Column("rows_rejected", sa.Integer(), nullable=False),
        sa.Column("rows_removed", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_grammar_import_runs_source_sha256",
        "grammar_import_runs",
        ["source_sha256"],
    )


def downgrade() -> None:
    op.drop_index("ix_grammar_import_runs_source_sha256", table_name="grammar_import_runs")
    op.drop_table("grammar_import_runs")
    op.drop_index("ix_grammar_points_source_sha256", table_name="grammar_points")
    op.drop_index("ix_grammar_points_category", table_name="grammar_points")
    op.drop_index("ix_grammar_points_kind", table_name="grammar_points")
    op.drop_index("ix_grammar_points_hsk_level", table_name="grammar_points")
    op.drop_table("grammar_points")
