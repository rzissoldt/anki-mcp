"""CLI smoke tests using FakeAnkiProvider injection via env is limited;
we exercise Typer commands that do not need a live Anki where possible,
and sync through the service layer already covered in unit tests.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from sprachapp_mcp.cli import app
from sprachapp_mcp.config import Settings

runner = CliRunner()
SUBTLEX_FIXTURE = Path(__file__).parents[1] / "fixtures" / "subtlex_combined_sample.txt"
HSK_GRAMMAR_FIXTURE = Path(__file__).parents[1] / "fixtures" / "hsk_grammar"


def test_db_stats_smoke(settings: Settings, session) -> None:
    # session fixture creates schema; CLI will re-init against same env URL
    result = runner.invoke(app, ["db", "stats", "--json"])
    assert result.exit_code == 0
    assert "notes_total" in result.stdout


def test_db_upgrade_smoke(settings: Settings) -> None:
    result = runner.invoke(app, ["db", "upgrade"])
    assert result.exit_code == 0
    assert "migrated" in result.stdout.lower() or result.exit_code == 0


def test_subtlex_import_and_inspect_json(settings: Settings) -> None:
    imported = runner.invoke(
        app,
        ["subtlex", "import", str(SUBTLEX_FIXTURE), "--json"],
    )
    assert imported.exit_code == 0, imported.stdout
    assert json.loads(imported.stdout)["rows_imported"] == 3

    inspected = runner.invoke(app, ["subtlex", "inspect", "比赛", "--json"])
    assert inspected.exit_code == 0, inspected.stdout
    payload = json.loads(inspected.stdout)
    assert payload["subtlex"]["frequency_rank"] == 2

    missing = runner.invoke(app, ["subtlex", "inspect", "不存在", "--json"])
    assert missing.exit_code == 0
    assert json.loads(missing.stdout)["subtlex"] is None


def test_hsk_grammar_import_json(settings: Settings) -> None:
    imported = runner.invoke(
        app,
        ["hsk-grammar", "import", str(HSK_GRAMMAR_FIXTURE), "--json"],
    )
    assert imported.exit_code == 0, imported.stdout
    payload = json.loads(imported.stdout)
    assert payload["rows_imported"] >= 8
    assert payload["unchanged"] is False

    again = runner.invoke(
        app,
        ["hsk-grammar", "import", str(HSK_GRAMMAR_FIXTURE), "--json"],
    )
    assert again.exit_code == 0, again.stdout
    assert json.loads(again.stdout)["unchanged"] is True

    forced = runner.invoke(
        app,
        ["hsk-grammar", "import", str(HSK_GRAMMAR_FIXTURE), "--force", "--json"],
    )
    assert forced.exit_code == 0, forced.stdout
    forced_payload = json.loads(forced.stdout)
    assert forced_payload["unchanged"] is False
    assert forced_payload["rows_imported"] >= 8
