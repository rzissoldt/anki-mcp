"""FastAPI dependencies for the stats HTTP API."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from sprachapp_mcp.db.session import session_scope


def get_db_session() -> Iterator[Session]:
    """Yield a transactional SQLAlchemy session for one request."""
    with session_scope() as session:
        yield session
