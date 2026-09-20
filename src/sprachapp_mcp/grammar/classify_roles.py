"""One-shot classification of grammar structures into role + family."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from sprachapp_mcp.grammar.parser import GrammarParser, ParsedGrammarRow
from sprachapp_mcp.grammar.roles import STRUCTURE_FAMILIES, StructureFamily, StructureRole

CLASSIFY_SYSTEM_PROMPT = """\
You classify HSK syllabus grammar structures for Chinese sentence practice.

Return JSON: {"items":[{"index":0,"role":"core"|"focus","family":"..."}, ...]}

Roles:
- core: everyday sentence scaffolding that combines freely (是/有, SVO/adjective \
predicate, 吗/谁 questions, 了着过在 aspect, simple 连动/双宾/存现, numbers/time, \
HSK1 sequencing like ……，也…… / 还). These form the frame of a practice sentence.
- focus: the pedagogical point of the sentence — at most one per sentence \
(把/被/比/是……的/兼语/反问, conditional/contrast complexes, heavy 固定格式).

Hard rules:
- category 固定格式 → always role=focus, family=fixed_pattern
- category 短语 → always role=focus, family=fixed_phrase
- category 语段（句群） → always role=focus, family=discourse

Allowed families (exact strings):
predicate, shi_you, question, aspect, existence, serial, ba, bei, bi, shi_de, \
pivotal, compound, fixed_pattern, fixed_phrase, numbers_time, discourse

Family guide:
- predicate: SVO / adjective / noun predicates, 的, basic clause types
- shi_you: 是-sentences, 有-sentences (possession/existence with 有)
- question: 吗, 谁, 什么, A-not-A, etc. (not rhetorical 反问 → still question if simple)
- aspect: 了着过在 / progressive / experiential
- existence: 存现句
- serial: 连动, 双宾语
- ba / bei / bi / shi_de / pivotal: 把 / 被 / 比 / 是……的 / 兼语
- compound: 复句 (conditionals, contrast, cause, etc.) — usually focus except \
simple HSK1 parallel ……，也…… / 还 which are core+compound
- numbers_time: numbers, time expressions
- discourse: paragraph/text cohesion beyond the sentence
"""


def _row_payload(index: int, row: ParsedGrammarRow) -> dict[str, Any]:
    return {
        "index": index,
        "hsk_level": row.hsk_level,
        "category": row.category,
        "subcategory": row.subcategory,
        "detail": row.detail,
        "content": row.content,
        "pattern": row.pattern,
    }


def classify_row_heuristic(row: ParsedGrammarRow) -> tuple[StructureRole, StructureFamily]:
    """Deterministic bootstrap classifier matching the pedagogical criteria."""
    category = row.category
    subcategory = row.subcategory
    detail = row.detail
    content = row.content
    blob = f"{detail} {content} {row.pattern}"

    if category == "固定格式":
        return "focus", "fixed_pattern"
    if category == "短语":
        return "focus", "fixed_phrase"
    if category == "语段（句群）":
        return "focus", "discourse"
    if category == "动作的态":
        return "core", "aspect"

    if category in {"特殊表达法"} or "数的" in subcategory or "时间" in subcategory:
        return "core", "numbers_time"

    if "把" in detail or "“把”" in detail:
        return "focus", "ba"
    if "被动" in detail or "被" in detail:
        return "focus", "bei"
    if "比较" in detail or "比" in detail:
        return "focus", "bi"
    if "是……的" in detail or "是……的" in content or "“是……的”" in detail:
        return "focus", "shi_de"
    if "兼语" in detail:
        return "focus", "pivotal"
    if "反问" in detail:
        return "focus", "question"
    if "重动" in detail:
        return "focus", "serial"

    if "存现" in detail:
        return "core", "existence"
    if "连动" in detail:
        # Late serial with causal/contrast relations → focus
        if row.hsk_level >= 5 or any(x in content for x in ("因果", "转折", "条件")):
            return "focus", "serial"
        return "core", "serial"
    if "双宾语" in detail:
        return "core", "serial"

    if "是" in detail and "字句" in detail:
        return "core", "shi_you"
    if "有" in detail and "字句" in detail:
        return "core", "shi_you"

    if subcategory == "句类" and ("疑问" in detail or "疑问" in content):
        return "core", "question"
    if any(x in blob for x in ("吗", "谁", "什么", "哪儿", "多少", "怎么", "呢")):
        if "反问" not in detail:
            return "core", "question"

    if subcategory in {"复句", "简单复句", "多重复句"} or "复句" in detail:
        # HSK1 parallel / additive frames stay core
        if row.hsk_level <= 2 and any(
            x in content for x in ("也……", "还", "……，也", "一边……一边")
        ):
            return "core", "compound"
        if row.hsk_level <= 1 and ("也" in content or "还" in content):
            return "core", "compound"
        return "focus", "compound"

    if subcategory == "句型" and "单句" in detail:
        return "core", "predicate"

    if any(x in blob for x in ("了1", "了2", "着", "过", "正在", "在/正在")):
        return "core", "aspect"

    if "要……了" in content or "要……了" in detail:
        return "focus", "aspect"

    return "core", "predicate"


def classify_structures_heuristic(
    rows: list[ParsedGrammarRow],
) -> list[dict[str, Any]]:
    """Classify every structure with the deterministic heuristic."""
    out: list[dict[str, Any]] = []
    for row in rows:
        role, family = classify_row_heuristic(row)
        out.append(_overlay_entry(row, role, family))
    return out


def _overlay_entry(
    row: ParsedGrammarRow,
    role: StructureRole,
    family: StructureFamily,
) -> dict[str, Any]:
    return {
        "hsk_level": row.hsk_level,
        "category": row.category,
        "subcategory": row.subcategory,
        "detail": row.detail,
        "content": row.content,
        "role": role,
        "family": family,
    }


def _chat_completions_url(base: str) -> str:
    cleaned = base.rstrip("/")
    if cleaned.endswith("/chat/completions"):
        return cleaned
    if cleaned.endswith("/v1"):
        return f"{cleaned}/chat/completions"
    return f"{cleaned}/chat/completions"


def _parse_items(raw_text: str) -> list[dict[str, Any]]:
    text = raw_text.strip()
    # Strip optional markdown fences
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    data = json.loads(text)
    if isinstance(data, dict) and "items" in data:
        items = data["items"]
    elif isinstance(data, list):
        items = data
    else:
        raise ValueError("LLM response must be a list or {items: [...]}")
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    return items


def _should_inject_thinking_kwargs(api_url: str) -> bool:
    try:
        from urllib.parse import urlparse

        host = urlparse(api_url).hostname or ""
    except Exception:
        return True
    return host != "generativelanguage.googleapis.com"


def classify_batch_llm(
    rows: list[ParsedGrammarRow],
    *,
    api_url: str,
    model: str,
    api_key: str | None = None,
    timeout: float = 120.0,
) -> list[tuple[StructureRole, StructureFamily]]:
    """Classify a batch of structures via OpenAI-compatible chat completions."""
    payload_rows = [_row_payload(i, row) for i, row in enumerate(rows)]
    body: dict[str, Any] = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": CLASSIFY_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Classify each structure. Return one item per index.\n\n"
                    + json.dumps(payload_rows, ensure_ascii=False)
                ),
            },
        ],
        "response_format": {"type": "json_object"},
    }
    if _should_inject_thinking_kwargs(api_url):
        body["chat_template_kwargs"] = {"enable_thinking": False}
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    with httpx.Client(timeout=timeout) as client:
        response = client.post(_chat_completions_url(api_url), headers=headers, json=body)
        if response.status_code >= 400:
            detail = response.text[:500]
            raise RuntimeError(f"LLM HTTP {response.status_code}: {detail}")
        data = response.json()

    content = data["choices"][0]["message"]["content"]
    items = _parse_items(content)
    by_index: dict[int, tuple[StructureRole, StructureFamily]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        idx = int(item["index"])
        role = str(item.get("role") or "").strip()
        family = str(item.get("family") or "").strip()
        if role not in {"core", "focus"}:
            raise ValueError(f"Invalid role for index {idx}: {role}")
        if family not in STRUCTURE_FAMILIES:
            raise ValueError(f"Invalid family for index {idx}: {family}")
        by_index[idx] = (role, family)  # type: ignore[assignment]

    results: list[tuple[StructureRole, StructureFamily]] = []
    for i, row in enumerate(rows):
        if i in by_index:
            results.append(by_index[i])
        else:
            results.append(classify_row_heuristic(row))
    return results


def classify_structures_llm(
    rows: list[ParsedGrammarRow],
    *,
    api_url: str,
    model: str,
    api_key: str | None = None,
    batch_size: int = 40,
) -> list[dict[str, Any]]:
    """Classify all structures in batches; falls back to heuristic per missing item."""
    out: list[dict[str, Any]] = []
    for start in range(0, len(rows), batch_size):
        batch = rows[start : start + batch_size]
        classified = classify_batch_llm(
            batch,
            api_url=api_url,
            model=model,
            api_key=api_key,
        )
        for row, (role, family) in zip(batch, classified, strict=True):
            # Enforce hard category rules after LLM
            if row.category == "固定格式":
                role, family = "focus", "fixed_pattern"
            elif row.category == "短语":
                role, family = "focus", "fixed_phrase"
            elif row.category == "语段（句群）":
                role, family = "focus", "discourse"
            out.append(_overlay_entry(row, role, family))
    return out


def load_structure_rows(directory: Path) -> list[ParsedGrammarRow]:
    accepted, _rejected = GrammarParser().parse_directory(directory)
    return [row for row in accepted if row.kind == "structure"]


def write_roles_overlay(path: Path, entries: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def chat_env_from_environ() -> tuple[str, str, str | None]:
    api_url = (os.environ.get("CHAT_API_URL") or "").strip()
    model = (os.environ.get("CHAT_MODEL") or "").strip()
    api_key = (os.environ.get("CHAT_API_KEY") or "").strip() or None
    if not api_url:
        raise RuntimeError("CHAT_API_URL is required for LLM classification")
    if not model:
        raise RuntimeError("CHAT_MODEL is required for LLM classification")
    return api_url, model, api_key
