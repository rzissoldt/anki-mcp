"""Opt-in smoke test against locally downloaded OpenHowNet core resources."""

from __future__ import annotations

import os

import pytest

from sprachapp_mcp.config import Settings
from sprachapp_mcp.hownet.client import OpenHownetSource

WORDS = {"比赛", "参加", "朋友", "苹果", "孩子", "吃", "学校", "运动", "汽车", "医院"}


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("HOWNET_INTEGRATION") != "1",
    reason="set HOWNET_INTEGRATION=1 after running `sprachapp setup hownet`",
)
def test_ten_chinese_words_exist_in_local_hownet() -> None:
    source = OpenHownetSource(Settings().hownet_data_dir)
    source.resource_signature()
    found = {sense.zh_word for sense in source.iter_senses() if sense.zh_word in WORDS}
    assert found == WORDS
