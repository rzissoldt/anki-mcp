"""Helpers to create or migrate the local database schema."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine

from sprachapp_mcp.db.models import Base


def project_root() -> Path:
    """Directory that contains alembic.ini.

    In the repo layout (src/sprachapp_mcp/db/schema.py) that is parents[3];
    a non-editable install (site-packages) breaks that assumption. Fall back
    to CWD and /app - both contain alembic.ini in the Docker image.
    """
    candidates = (
        Path(__file__).resolve().parents[3],
        Path.cwd(),
        Path("/app"),
    )
    for candidate in candidates:
        if (candidate / "alembic.ini").is_file():
            return candidate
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
