"""HTTP smoke tests for the grammar catalog API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import sprachapp_mcp.api.app as api_app
from sprachapp_mcp.api.app import create_app
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import GrammarPoint
from sprachapp_mcp.db.schema import create_all
from sprachapp_mcp.db.session import init_db
from sprachapp_mcp.grammar.importer import GrammarImporter

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "hsk_grammar"


def test_grammar_catalog_api(
    session: Session,
    settings: Settings,
) -> None:
    assert GrammarImporter(session).import_directory(FIXTURES).rows_imported > 0
    session.commit()
    structure_ids = {
        point.id
        for point in session.scalars(
            select(GrammarPoint).where(GrammarPoint.kind == "structure")
        ).all()
    }
    assert structure_ids
    session.close()

    init_db(settings)
    create_all(init_db(settings))
    api_app._initialized = False
    client = TestClient(create_app())

    response = client.get("/api/grammar/structures")
    assert response.status_code == 200
    payload = response.json()
    rows = payload["structures"]
    assert len(rows) == len(structure_ids)
    assert {row["id"] for row in rows} == structure_ids
    assert set(rows[0]) == {
        "id",
        "hsk_level",
        "band_label",
        "pattern",
        "category",
        "subcategory",
        "detail",
        "hint_de",
        "category_de",
        "subcategory_de",
        "role",
        "family",
    }
    # hint_de may be filled when the process HSK_GRAMMAR_DIR has overlays that
    # share identity with fixture rows; field must still be present.
    assert "hint_de" in rows[0]
    assert all(row["hsk_level"] in {1, 4} for row in rows)

    capped = client.get("/api/grammar/structures?max_hsk_level=1")
    assert capped.status_code == 200
    capped_rows = capped.json()["structures"]
    assert capped_rows
    assert all(row["hsk_level"] <= 1 for row in capped_rows)
    assert all(row["band_label"] == "1" for row in capped_rows)
    assert len(capped_rows) < len(rows)

    invalid = client.get("/api/grammar/structures?max_hsk_level=0")
    assert invalid.status_code == 422
