"""Helpers to create or migrate the local database schema."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from sprachapp_mcp.db.models import Base


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def alembic_config(database_url: str | None = None) -> Config:
    cfg = Config(str(project_root() / "alembic.ini"))
    if database_url is not None:
        cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


def upgrade_head(database_url: str | None = None) -> None:
    """Run Alembic migrations to head."""
    command.upgrade(alembic_config(database_url), "head")


def create_all(engine: Engine) -> None:
    """Create all tables directly (useful for in-memory tests)."""
    Base.metadata.create_all(bind=engine)
