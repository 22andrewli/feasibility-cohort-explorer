# Feasibility Cohort Explorer

**"How many patients match these criteria?"** — answered in plain English, instantly.

A self-service cohort feasibility tool: a researcher describes inclusion/exclusion
criteria conversationally ("diabetic patients over 60 on metformin, excluding anyone
with kidney failure") and gets a live patient count with breakdowns, refining the
cohort like they're talking to an analyst.

> **Synthetic data only.** The database is generated with
> [Synthea](https://github.com/synthetichealth/synthea) (MITRE, Apache-2.0).
> No real patients, no PHI.

## The design decision worth reading

Natural language is **never** translated to SQL. Instead:

```
NL message ──LLM──▶ Criteria IR (validated JSON) ──deterministic compiler──▶ parameterized SQL ──▶ DuckDB
```

- The LLM's only job is producing a small, schema-constrained **Criteria IR**
  (5 criterion types: age, gender, condition, medication, observation).
- Every clinical concept is grounded through a **terminology dictionary**: the model
  must resolve language to real codes via a `search_codes` tool — ICD-10-CM for
  diagnoses, NDC-derived drug names for medications, LOINC for labs — and the server
  re-validates every code before anything runs.
- The IR → SQL compiler is a pure, unit-tested module with **no LLM inside it**:
  operator whitelists, parameterized queries, and code lists that come only from the
  build-time crosswalk. Hallucinated columns and SQL injection are structurally
  impossible, and unknown concepts fail honestly ("not in this dataset") instead of
  silently returning zero.

### Two-tier terminology

Synthea emits SNOMED / RxNorm / LOINC, while the canonical vocabularies here are
ICD-10-CM / NDC / LOINC. A build step crosswalks them by normalized-name matching and
records per-concept patient counts, so the AI layer always knows whether a concept
actually exists in the data. ICD-10 criteria are hierarchy-aware (`E11` covers all
`E11.x`).

## Architecture

```
frontend/     React + Vite + Tailwind + Recharts (chat pane + live cohort summary)
api/          FastAPI (Vercel Python function)
  engine/     Criteria IR, validation, SQL builder, count_cohort — pure, LLM-free
  ai.py       NL + cohort state -> IR (Anthropic API, structured output + tool use)
mcp_server/   MCP server exposing the same engine to any MCP client
scripts/      Synthea generation, DuckDB build, dictionary/crosswalk build
data/         synthea.duckdb, dictionary.json, vocab/ (ICD-10-CM, NDC, HCPCS)
tests/        pytest suite for the engine (runs on a 1K-patient smoke dataset)
```

## Rebuilding the data

```bash
brew install openjdk                      # Synthea needs a modern JDK
# download synthea-with-dependencies.jar into synthea/
scripts/generate_synthea.sh 100000        # ~90 min, ~18 GB of CSV
.venv/bin/python scripts/build_db.py output/csv data/synthea.duckdb
.venv/bin/python scripts/build_dictionary.py data/synthea.duckdb data/vocab data/dictionary.json
```

## Local development

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r api/requirements.txt pytest uvicorn mcp
.venv/bin/python -m pytest tests/                          # engine tests
ANTHROPIC_API_KEY=... .venv/bin/uvicorn index:app --app-dir api --port 8000
cd frontend && npm install && npm run dev                  # proxies /api -> :8000
```

## MCP server (Claude Desktop)

The same `count_cohort` engine is exposed as MCP tools (`count_cohort_tool`,
`list_available_concepts`). Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "feasibility": {
      "command": "/path/to/repo/.venv/bin/python",
      "args": ["/path/to/repo/mcp_server/server.py"]
    }
  }
}
```

Then ask Claude Desktop: *"How many diabetic patients over 60 are on metformin?"*

## Deploy

One Vercel project: static Vite build + `api/index.py` as a Python (FastAPI)
function with the DuckDB file bundled via `includeFiles`. Set `ANTHROPIC_API_KEY`
in project env vars. The LLM key never reaches the browser.
