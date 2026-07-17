# Feasibility Cohort Explorer

**Ask for a patient cohort in plain English, get an instant count.**

Natural language → a validated structured query → deterministic SQL over 114,594
synthetic patients. The model never writes SQL and never invents a medical code.

**[Live demo](https://feasibility-cohort-explorer.vercel.app)** ·
Synthetic data only ([Synthea](https://github.com/synthetichealth/synthea), MITRE,
Apache-2.0) — no real patients, no PHI.

---

## Problem

In clinical research, every study starts at the same gate: *are there enough patients
who meet these criteria to make this viable?* Answering it means a data analyst
hand-writing SQL against a patient database — so every question becomes a ticket and a
wait, and the researcher who actually knows the clinical question can't iterate on it.
The obvious fix — point an LLM at the database and let it write SQL — trades the wait
for a worse problem: a query that looks authoritative, references a column or a
diagnosis code that doesn't exist, and quietly returns a number nobody can trust.

## What I built

A two-pane tool where a researcher describes a cohort conversationally ("diabetic
patients over 60 on metformin, excluding anyone with kidney failure") and watches the
patient count, criteria chips, and demographic breakdowns update live.

The design decision worth the read is what sits between the chat and the database:

```
NL message ──LLM──▶ Criteria IR (validated JSON) ──deterministic compiler──▶ parameterized SQL ──▶ DuckDB
```

- **The LLM's only job is producing a small, schema-constrained IR** — five criterion
  types (age, gender, condition, medication, lab), nothing else. It cannot emit SQL.
- **Every clinical concept is grounded to a real code.** The model must resolve
  language through a `search_codes` tool backed by a build-time terminology dictionary
  (ICD-10-CM diagnoses, NDC drug names, LOINC labs), and the server re-validates every
  code before anything touches the database. A code it can't find is reported as
  "not in this dataset" rather than silently returning zero.
- **The IR → SQL compiler contains no LLM.** Operator whitelists, parameterized
  queries, and code lists drawn only from the crosswalk. Hallucinated columns and SQL
  injection aren't guarded against — they're unrepresentable.
- **The same engine answers over MCP**, so Claude Desktop can query the database
  directly with no separate implementation to keep in sync.

Two problems specific to real healthcare data shaped the build:

**The vocabularies don't match the data.** Synthea emits SNOMED, RxNorm, and LOINC;
the canonical code lists are ICD-10-CM, NDC, and HCPCS (the same 261,126 codes behind
my [Codeset Builder](https://github.com/22andrewli/intelligent-search)). A build step
crosswalks them by normalized-name matching and records per-concept patient counts, so
the AI layer always knows whether a concept actually exists in the data.

**Coverage is uneven, and pretending otherwise is a lie.** Synthea models
general-population lives: hypertension has 26,071 patients, lupus has 7, glioblastoma
has none. Asking for an absent concept used to dead-end at an honest zero with no hint
of what to ask instead. Now a query that lands on a concept under 100 patients surfaces
a therapeutic-area coverage table derived from ICD-10 chapters. It triggers on the
*concept asked for*, not the cohort count — a narrow cohort built from well-covered
concepts is a real feasibility answer, not a data gap, so it stays quiet there.

## Outcome

> This is a clean-room portfolio build on public synthetic data — the outcomes below are
> properties of the system, not business results.

- **Zero hallucinated codes by construction.** Every code is validated against 261,126
  real vocabulary entries before execution; unknown concepts fail honestly instead of
  returning a confident zero.
- **~75 ms median counts** across 114,594 patients (2.3M patient-condition pairs, 4.9M
  lab results) — a feasibility question answered in the time it takes to type the next
  one, versus an analyst ticket.
- **The engine is deterministic and testable** because the LLM is outside it: 40 tests
  covering IR validation, SQL safety, crosswalk logic, and coverage detection run in
  0.2s on a committed 1K-patient fixture.
- **One engine, two surfaces** — the web app and the MCP server return identical counts
  from the same module.

---

## Architecture

```
frontend/     React + Vite + Tailwind + Recharts (chat pane + live cohort summary)
api/
  engine/     Criteria IR, validation, SQL builder, count_cohort — pure, LLM-free
  ai.py       NL + cohort state -> IR (Anthropic API, structured output + tool use)
  index.py    FastAPI (Vercel Python function)
mcp_server/   MCP server exposing the same engine to any MCP client
scripts/      Synthea generation, DuckDB build, dictionary/crosswalk build
data/         synthea.duckdb, dictionary.json, vocab/ (ICD-10-CM, NDC, HCPCS)
tests/        pytest suite (runs on a 1K-patient smoke dataset)
```

| | |
|---|---|
| **Stack** | Python · FastAPI · DuckDB · Claude (`claude-opus-4-8`) · React · TypeScript · Tailwind · Recharts · MCP |
| **Data** | 114,594 synthetic patients · 2.3M patient-condition pairs · 767K patient-medication pairs · 4.9M lab results |
| **Terminology** | 46,881 ICD-10-CM · 205,638 NDC (36,263 distinct drugs) · 8,607 HCPCS |
| **Deploy** | Single Vercel project — static frontend + Python function with the 41 MB DuckDB bundled |

## Running it

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r api/requirements.txt pytest uvicorn mcp
.venv/bin/python -m pytest tests/                          # engine tests
ANTHROPIC_API_KEY=... .venv/bin/uvicorn index:app --app-dir api --port 8000
cd frontend && npm install && npm run dev                  # proxies /api -> :8000
```

The API key is server-side only and never reaches the browser.

### Rebuilding the data

The generated database and dictionary are committed, so the repo runs as-is. To
regenerate:

```bash
brew install openjdk                      # Synthea needs a modern JDK
scripts/generate_synthea.sh 100000        # ~55 min, ~16 GB of CSV
.venv/bin/python scripts/build_db.py output/csv data/synthea.duckdb
.venv/bin/python scripts/build_dictionary.py data/synthea.duckdb data/vocab data/dictionary.json
```

### MCP server (Claude Desktop)

The same `count_cohort` engine is exposed as MCP tools (`count_cohort_tool`,
`list_available_concepts`):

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
