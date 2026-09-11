"""Tests for OpenHowNet import, structured sememes, lookup, and CLI."""

from __future__ import annotations

import json
from collections.abc import Iterable

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from sprachapp_mcp.cli import app
from sprachapp_mcp.config import Settings
from sprachapp_mcp.db.models import HownetImportRun, Sememe, Sense, SenseSememe
from sprachapp_mcp.errors import HownetImportError
from sprachapp_mcp.hownet.client import HownetSememeNode, HownetSenseData
from sprachapp_mcp.hownet.importer import HownetImporter
from sprachapp_mcp.hownet.service import HownetService

runner = CliRunner()


class FakeHownetSource:
    def __init__(
        self,
        senses: Iterable[HownetSenseData],
        signature: str = "a" * 64,
    ) -> None:
        self.senses = list(senses)
        self.signature = signature
        self.downloaded = False

    def download(self) -> None:
        self.downloaded = True

    def resource_signature(self) -> str:
        return self.signature

    def iter_senses(self) -> Iterable[HownetSenseData]:
        return iter(self.senses)


class BrokenHownetSource(FakeHownetSource):
    def iter_senses(self) -> Iterable[HownetSenseData]:
        raise RuntimeError("broken fixture")


def sample_senses() -> list[HownetSenseData]:
    fruit = HownetSememeNode("fruit", "水果", 100)
    consume = HownetSememeNode(
        "consume",
        "摄取",
        200,
        children=[
            HownetSememeNode("human", "人", 500, role="agent"),
            HownetSememeNode("food", "食物", 300, role="patient"),
        ],
    )
    return [
        HownetSenseData(
            sense_id="244397",
            zh_word="苹果",
            en_word="apple",
            zh_pos="noun",
            en_pos="noun",
            definition="{fruit|水果}",
            sememe_tree=[fruit],
        ),
        HownetSenseData(
            sense_id="244398",
            zh_word="苹果",
            en_word="Apple",
            zh_pos="noun",
            en_pos="noun",
            definition="{computer|电脑}",
            sememe_tree=[HownetSememeNode("computer", "电脑", 20)],
        ),
        HownetSenseData(
            sense_id="100001",
            zh_word="吃",
            en_word="eat",
            zh_pos="verb",
            en_pos="verb",
            definition="{consume|摄取:agent={human|人},patient={food|食物}}",
            sememe_tree=[consume],
        ),
    ]


def test_import_lookup_tree_and_idempotence(session: Session) -> None:
    source = FakeHownetSource(sample_senses())
    first = HownetImporter(session, source, batch_size=2).import_all()
    session.commit()

    assert first.senses_imported == 3
    assert first.words_created == 2
    assert first.sememes_imported == 5
    assert session.scalar(select(func.count(SenseSememe.id))) == 5

    lookup = HownetService(session).inspect(" 苹果 ")
    assert lookup is not None
    assert lookup.sense_status == "ambiguous"
    assert [sense.sense_id for sense in lookup.senses] == ["244397", "244398"]
    assert lookup.senses[0].sememe_list[0]["name_en"] == "fruit"

    eat = HownetService(session).inspect("吃")
    assert eat is not None
    children = eat.senses[0].sememe_tree[0]["children"]
    assert [child["role"] for child in children] == ["agent", "patient"]

    second = HownetImporter(session, source).import_all()
    assert second.unchanged is True
    assert second.import_run_id == first.import_run_id
    assert session.scalar(select(func.count(HownetImportRun.id))) == 1
    assert HownetService(session).inspect("不存在") is None


def test_reimport_updates_and_removes_stale_senses(session: Session) -> None:
    HownetImporter(session, FakeHownetSource(sample_senses())).import_all()
    replacement = [
        HownetSenseData(
            sense_id="244397",
            zh_word="苹果",
            en_word="apple fruit",
            zh_pos="noun",
            en_pos="noun",
            definition="updated",
            sememe_tree=[HownetSememeNode("fruit", "水果", 101)],
        )
    ]
    result = HownetImporter(
        session,
        FakeHownetSource(replacement, signature="b" * 64),
    ).import_all()

    assert result.senses_removed == 2
    assert session.scalar(select(func.count(Sense.id))) == 1
    assert session.scalar(select(func.count(SenseSememe.id))) == 1
    assert session.scalar(select(func.count(Sememe.id))) == 1
    lookup = HownetService(session).inspect("苹果")
    assert lookup is not None
    assert lookup.senses[0].en_word == "apple fruit"


def test_invalid_and_duplicate_senses_are_rejected(session: Session) -> None:
    values = sample_senses()[:1]
    values.extend(
        [
            values[0],
            HownetSenseData("", "词", "word", None, None, "", []),
            HownetSenseData("x", "  ", "blank", None, None, "", []),
        ]
    )
    result = HownetImporter(session, FakeHownetSource(values)).import_all()

    assert result.senses_read == 4
    assert result.senses_imported == 1
    assert result.senses_rejected == 3
    assert len(result.rejected_examples) == 3


def test_failed_import_can_be_rolled_back_without_partial_data(session: Session) -> None:
    with pytest.raises(HownetImportError):
        HownetImporter(session, BrokenHownetSource([])).import_all()
    session.rollback()

    assert session.scalar(select(func.count(Sense.id))) == 0
    assert session.scalar(select(func.count(HownetImportRun.id))) == 0


def test_hownet_cli_import_inspect_and_setup(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = FakeHownetSource(sample_senses())
    monkeypatch.setattr("sprachapp_mcp.cli.OpenHownetSource", lambda _path: source)

    setup = runner.invoke(app, ["setup", "hownet"])
    assert setup.exit_code == 0, setup.stdout
    assert source.downloaded is True

    imported = runner.invoke(app, ["hownet", "import", "--json"])
    assert imported.exit_code == 0, imported.stdout
    assert json.loads(imported.stdout)["senses_imported"] == 3

    inspected = runner.invoke(app, ["hownet", "inspect", "苹果", "--json"])
    assert inspected.exit_code == 0, inspected.stdout
    payload = json.loads(inspected.stdout)
    assert payload["hownet"]["sense_status"] == "ambiguous"
    assert payload["semantic_confidence"] == 1.0

    missing = runner.invoke(app, ["hownet", "inspect", "不存在", "--json"])
    assert missing.exit_code == 0
    assert json.loads(missing.stdout)["hownet"] is None
    assert json.loads(missing.stdout)["semantic_confidence"] == 0.0
