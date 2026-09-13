"""Migration tests for upgrading existing Anki-only databases."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text

from sprachapp_mcp.config import clear_settings_cache
from sprachapp_mcp.db.schema import alembic_config


def test_existing_word_links_are_migrated_to_canonical_words(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_path = tmp_path / "migration.db"
    database_url = f"sqlite:///{database_path}"
    monkeypatch.setenv("SPRACHAPP_DATABASE_URL", database_url)
    clear_settings_cache()
    config = alembic_config(database_url)
    command.upgrade(config, "0001_initial")

    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                INSERT INTO anki_notes (
                    note_id, model_name, deck_name, tags_json, fields_json,
                    is_active, chinese
                ) VALUES (
                    1, 'Chinese Vocabulary', 'Chinese', '[]', '{}', 1, '比赛'
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO anki_word_links (
                    word_id, word_key, note_id, card_id, mapping_confidence, is_primary
                ) VALUES (7, '比赛', 1, NULL, 1.0, 1)
                """
            )
        )

    command.upgrade(config, "head")
    with engine.connect() as connection:
        word = connection.execute(
            text("SELECT id, normalized FROM words WHERE normalized = '比赛'")
        ).one()
        link = connection.execute(
            text("SELECT word_id FROM anki_word_links WHERE note_id = 1")
        ).one()
        foreign_keys = connection.execute(
            text("PRAGMA foreign_key_list('anki_word_links')")
        ).all()

    assert word == (7, "比赛")
    assert link.word_id == 7
    assert any(
        row._mapping["table"] == "words" and row._mapping["from"] == "word_id"
        for row in foreign_keys
    )
    engine.dispose()
    clear_settings_cache()


def test_hownet_migration_upgrades_and_downgrades(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = f"sqlite:///{tmp_path / 'hownet-migration.db'}"
    monkeypatch.setenv("SPRACHAPP_DATABASE_URL", database_url)
    clear_settings_cache()
    config = alembic_config(database_url)
    command.upgrade(config, "0002_words_subtlex")

    engine = create_engine(database_url)
    assert "senses" not in inspect(engine).get_table_names()

    command.upgrade(config, "0003_hownet")
    tables = set(inspect(engine).get_table_names())
    assert {"senses", "sememes", "sense_sememes", "hownet_import_runs"} <= tables

    command.downgrade(config, "0002_words_subtlex")
    tables = set(inspect(engine).get_table_names())
    assert "senses" not in tables
    assert "sememes" not in tables
    engine.dispose()
    clear_settings_cache()


def test_hsk_grammar_migration_upgrades_and_downgrades(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = f"sqlite:///{tmp_path / 'grammar-migration.db'}"
    monkeypatch.setenv("SPRACHAPP_DATABASE_URL", database_url)
    clear_settings_cache()
    config = alembic_config(database_url)
    command.upgrade(config, "0003_hownet")

    engine = create_engine(database_url)
    assert "grammar_points" not in inspect(engine).get_table_names()

    command.upgrade(config, "0004_hsk_grammar")
    tables = set(inspect(engine).get_table_names())
    assert {"grammar_points", "grammar_import_runs"} <= tables

    command.downgrade(config, "0003_hownet")
    tables = set(inspect(engine).get_table_names())
    assert "grammar_points" not in tables
    assert "grammar_import_runs" not in tables
    engine.dispose()
    clear_settings_cache()


def test_practice_evaluation_migration_upgrades_and_downgrades(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_url = f"sqlite:///{tmp_path / 'practice-migration.db'}"
    monkeypatch.setenv("SPRACHAPP_DATABASE_URL", database_url)
    clear_settings_cache()
    config = alembic_config(database_url)
    command.upgrade(config, "0004_hsk_grammar")

    engine = create_engine(database_url)
    assert "practice_evaluations" not in inspect(engine).get_table_names()

    command.upgrade(config, "head")
    tables = set(inspect(engine).get_table_names())
    assert {
        "practice_evaluations",
        "practice_word_scores",
        "practice_structure_scores",
    } <= tables

    command.downgrade(config, "0004_hsk_grammar")
    tables = set(inspect(engine).get_table_names())
    assert "practice_evaluations" not in tables
    assert "practice_word_scores" not in tables
    assert "practice_structure_scores" not in tables
    engine.dispose()
    clear_settings_cache()
