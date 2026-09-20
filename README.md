# SprachApp MCP

Local vocabulary engine and MCP server that connects a personal Anki collection with offline lexical data sources.

This repository currently implements project foundation, AnkiConnect synchronization,
local SUBTLEX-CH enrichment, OpenHowNet sense/sememe lookup, personalized vocabulary
sampling, semantic search, and a local MCP server.

## Features (current)

- Python 3.12 package managed with `uv`
- Configurable AnkiConnect provider (`AnkiProvider` abstraction)
- Idempotent note/card import with soft deletes
- Configurable field mapping for Chinese / meaning / pinyin
- Local SQLite persistence + Alembic migrations
- CLI for status, decks, sync, and DB stats
- Canonical `words` table shared by Anki and lexical sources
- Idempotent SUBTLEX-CH frequency/POS import and offline lookup
- Idempotent OpenHowNet sense/sememe import and structured offline lookup
- Deterministic Anki familiarity scoring across card templates
- POS-slot sampling weighted by learning state, SUBTLEX frequency, and POS confidence
- OpenHowNet shared-sememe search with known-word and familiarity filters
- MCP v2 tools: `sample_sentence_frame`, `sample_focus_structure`,
  `sample_vocabulary`, `inspect_vocabulary`, `find_related_vocabulary`,
  `record_practice_evaluation`
- Local FastAPI stats API for practice structure/vocabulary aggregates
- Vendored HSK 3.0 syllabus grammar rules with max-level filtering

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- Anki Desktop with the [AnkiConnect](https://foosoft.net/projects/anki-connect/) add-on (for live sync)

## Setup

```bash
uv sync --extra dev
cp .env.example .env
# edit .env: ANKI_DECK_FILTER, field candidates, database path
```

Ensure Anki is running and AnkiConnect listens on `http://127.0.0.1:8765`.

## Docker / Make

Lexical dumps (SUBTLEX-CH, OpenHowNet, HSK grammar) are **not** kept in git.
`docker compose build` downloads them inside the image and seeds SQLite; the first
container start copies that seed into a named volume.

```bash
make build          # long first build: download + import
make status         # AnkiConnect via host.docker.internal
make sync           # anki sync into the volume DB
make mcp            # stdio MCP server for Cursor
make stats
make prune          # wipe containers + volume (destructive)
```

Example Cursor MCP config:

```json
{
  "mcpServers": {
    "sprachapp": {
      "command": "docker",
      "args": ["compose", "-f", "/absolute/path/to/anki-mcp/docker-compose.yml", "run", "--rm", "-i", "sprachapp", "sprachapp-mcp"]
    }
  }
}
```

## First sync

```bash
uv run sprachapp anki status
uv run sprachapp anki decks
uv run sprachapp anki sync --full --deck Chinese
uv run sprachapp db stats
```

Incremental sync (safe upserts; soft deletes only on `--full`):

```bash
uv run sprachapp anki sync
```

JSON output is available on most commands via `--json`.

## SUBTLEX-CH enrichment

Download the **combined UTF-8 word frequency and PoS file** from the official
[SUBTLEX-CH page](https://www.ugent.be/pp/experimentele-psychologie/en/research/documents/subtlexch).
The data file is intentionally not redistributed in this repository. The publication
describes it as freely available for research purposes; verify the terms for your own
use case.

Import either the downloaded ZIP or its extracted UTF-8 text file:

```bash
uv run sprachapp subtlex import ./data/subtlex/SUBTLEX-CH-combined.zip
uv run sprachapp subtlex inspect 比赛
uv run sprachapp subtlex inspect 比赛 --json
uv run sprachapp db stats
```

`SUBTLEX_PATH` can provide a default source, allowing `sprachapp subtlex import`
without a positional path. Re-imports are transactional and idempotent. An unchanged
file is detected by SHA-256; importing a changed complete dataset updates matching
rows and removes stale SUBTLEX enrichments without deleting canonical words.

Stored measures include raw count, frequency per million, contextual diversity,
frequency rank and percentile, dominant PKU part of speech, complete POS counts and
normalized POS distribution, pinyin, and English translations when present.

When using these frequencies, cite:

> Cai, Q., & Brysbaert, M. (2010). SUBTLEX-CH: Chinese Word and Character
> Frequencies Based on Film Subtitles. *PLOS ONE, 5*(6), e10729.
> https://doi.org/10.1371/journal.pone.0010729

## OpenHowNet enrichment

OpenHowNet is accessed only during explicit setup/import. Runtime lookups read SQLite,
so they remain offline and do not initialize or traverse the OpenHowNet package.

```bash
uv run sprachapp setup hownet
uv run sprachapp hownet import
uv run sprachapp hownet inspect 苹果
uv run sprachapp hownet inspect 苹果 --json
uv run sprachapp db stats
```

`HOWNET_DATA_DIR` defaults to `./data/hownet`. The setup command downloads OpenHowNet's
core resources there; these large third-party data files are intentionally not committed.
Imports preserve source sense IDs, bilingual words/POS, definitions, flat sememe lists,
and structured sememe trees including roles and depth. Re-imports use a SHA-256 signature
of the core resources and update changed data without deleting canonical words.

The current basis integration maps exact normalized Chinese words to all matching senses.
Gloss/POS disambiguation, sememe relations, semantic neighbors, and compatibility
heuristics are separate later milestones.

OpenHowNet is MIT-licensed. When using its data/API, follow the citation guidance in the
[OpenHowNet project](https://github.com/thunlp/OpenHowNet).

## HSK grammar structures

Vendored New HSK (HSK 3.0) syllabus grammar rules from
[krmanik/HSK-3.0](https://github.com/krmanik/HSK-3.0) live in `data/hsk_grammar/`.
Only rule fields are imported (category / detail / pattern text) — no example sentences.

```bash
uv run sprachapp hsk-grammar import
uv run sprachapp db stats
```

`HSK_GRAMMAR_DIR` defaults to `./data/hsk_grammar`. Re-imports are idempotent via a
SHA-256 digest of the JSON files. Use `--force` after parser changes to re-normalize
stored rules (OCR spaces like `其 他` → `其他`, empty labels not sampled as structures).

## MCP server

The agent should call `sample_sentence_frame(max_hsk_level=N, count=2)` for everyday
scaffolding, then optionally `sample_focus_structure(max_hsk_level=N, count=1)` when
the sentence should carry one pedagogical focus structure. Returned rules are often
atomic; the agent composes a sentence plan, derives POS slots, then calls
`sample_vocabulary`. Semantic expansion is optional via
`find_related_vocabulary`. `inspect_vocabulary` is only a fallback for ambiguity
or missing lexical information. All runtime tool queries are offline and use SQLite.
All vocabulary tools accept `script: "simplified" | "traditional"`; the default
is `"simplified"`. Traditional output uses stored forms when available and otherwise
converts the canonical word locally.

Frontend hosts should inject the selected HSK level into the system prompt, for example:

> Max HSK level: 4. Only use grammar at or below this level. Call
> `sample_sentence_frame(max_hsk_level=4, count=2)` and optionally
> `sample_focus_structure(max_hsk_level=4, count=1)` before sampling vocabulary.

Start the stdio server:

```bash
uv run sprachapp-mcp
```

Example host configuration:

```json
{
  "mcpServers": {
    "sprachapp": {
      "command": "uv",
      "args": ["run", "--directory", "/absolute/path/to/anki-mcp", "sprachapp-mcp"]
    }
  }
}
```

## Stats HTTP API

Practice evaluations are write-only over MCP (`record_practice_evaluation`). For frontend
tabs (sentence-structure mastery, scored vocabulary), run the local FastAPI stats server:

```bash
uv run sprachapp-api
# or: make api
```

Default listen address is `http://127.0.0.1:8780`. Endpoints:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Liveness |
| `GET` | `/api/stats/overview` | Anki/lexicon/grammar counts + practice summary |
| `GET` | `/api/stats/structures` | Per-structure scores normalized to `[0, 1]` |
| `GET` | `/api/stats/vocabulary` | Per-word scores normalized to `[0, 1]` |
| `GET` | `/api/grammar/structures` | Full HSK structure catalog (`grammar_points.id`) |

Normalization: `normalized_score = total_points / (evaluation_count × 2)` where each
agent score is `0`, `1`, or `2`.

Example frontend fetches:

```typescript
const structures = await fetch(
  "http://127.0.0.1:8780/api/stats/structures?sort=normalized_score&order=asc"
).then((r) => r.json());

const vocabulary = await fetch(
  "http://127.0.0.1:8780/api/stats/vocabulary?only_known=true&limit=200"
).then((r) => r.json());
```

Set `SPRACHAPP_API_CORS_ORIGINS` to your frontend origin (comma-separated), e.g.
`http://localhost:5173`.

## Configuration

See [`.env.example`](.env.example). Important variables:

| Variable | Purpose |
|---|---|
| `ANKI_CONNECT_URL` | AnkiConnect endpoint |
| `ANKI_DECK_FILTER` | Default deck to sync |
| `ANKI_FIELD_CHINESE` | Candidate field names for the Chinese expression |
| `ANKI_FIELD_MEANING` | Candidate field names for the gloss |
| `ANKI_FIELD_PINYIN` | Candidate field names for pinyin |
| `SPRACHAPP_DATABASE_URL` | SQLite URL (default `sqlite:///./data/app.db`) |
| `HOWNET_DATA_DIR` | Local OpenHowNet core resources (default `./data/hownet`) |
| `HSK_GRAMMAR_DIR` | Vendored HSK grammar JSON (default `./data/hsk_grammar`) |
| `SPRACHAPP_API_HOST` | Stats API bind host (default `127.0.0.1`) |
| `SPRACHAPP_API_PORT` | Stats API port (default `8780`) |
| `SPRACHAPP_API_CORS_ORIGINS` | Allowed CORS origins for the stats API |

No Anki credentials are hard-coded. Optional `ANKI_API_KEY` is supported if AnkiConnect is configured with a key.

## Architecture

```text
Anki Desktop
    ↓ AnkiConnect HTTP
AnkiProvider
    ↓ mapping + upsert
Canonical words + Local SQLite
    ↑ SUBTLEX-CH / OpenHowNet / HSK grammar import
    ↓ structure sample → familiarity + POS sampling + sememe ranking
MCP tools / Vocabulary Engine
    ↓ practice_evaluations (write via MCP)
Stats HTTP API (read aggregates for frontend)
```

Runtime queries will use the local DB as source of truth. Only explicit sync commands talk to Anki.

## Development

```bash
uv run pytest
uv run ruff check src tests
uv run mypy src
```

Live AnkiConnect integration test (optional):

```bash
ANKI_INTEGRATION=1 uv run pytest -m integration
```

## Project layout

```text
src/sprachapp_mcp/
  config.py
  cli.py
  anki/          # provider, mapping, sync, familiarity scoring
  db/            # models, repository, migrations
  grammar/       # HSK syllabus rules import + structure sampling
  vocabulary/    # unified inspection, POS sampling, semantic search
  mcp/           # MCP v2 stdio server
tests/
data/            # local SQLite, HSK grammar, and lexical data
```

## Next milestones

1. Due / overdue review-priority scoring
2. OpenHowNet taxonomy relations and sense disambiguation
3. Semantic-role compatibility and word-set evaluation
4. Generated-example persistence and novelty scoring
5. Optional HSK word-list filtering for vocabulary sampling
