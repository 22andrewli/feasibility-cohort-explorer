"""FastAPI app — Vercel Python function entrypoint (exposes `app`)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

# Local dev convenience: load repo-root .env (Vercel injects env vars directly).
_env_file = Path(__file__).resolve().parent.parent / ".env"
if _env_file.exists():
    import os
    for line in _env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())

from fastapi import FastAPI, HTTPException, Query  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from ai import translate  # noqa: E402
from engine.cohort import count_cohort  # noqa: E402
from engine.ir import (  # noqa: E402
    CriteriaIR,
    load_dictionary,
    sparse_concepts,
    validate_ir,
)

app = FastAPI(title="Feasibility Cohort Explorer API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class QueryRequest(BaseModel):
    message: str
    cohort_state: Optional[CriteriaIR] = None


class CountRequest(BaseModel):
    ir: CriteriaIR


def _run_ir(ir: CriteriaIR) -> dict:
    """Validate, strip erroneous criteria, count, and report issues.

    Also attaches the coverage guide when the user asked for a concept this
    dataset barely has — otherwise they get an honest zero with no idea what to
    ask instead. Both /api/query and /api/count route through here, so removing
    a chip keeps the guide consistent with chat.
    """
    dictionary = load_dictionary()
    issues = validate_ir(ir, dictionary)
    error_crits = [i.criterion for i in issues if i.severity == "error"]

    def ok(crit) -> bool:
        return crit.model_dump() not in error_crits

    clean = CriteriaIR(
        inclusion=[c for c in ir.inclusion if ok(c)],
        exclusion=[c for c in ir.exclusion if ok(c)],
    )
    result = count_cohort(clean, dictionary=dictionary)
    payload = {
        "ir": clean.model_dump(),
        "issues": [i.model_dump() for i in issues],
        **result,
    }
    sparse = sparse_concepts(clean, dictionary)
    if sparse:
        payload["coverage"] = {
            "reason": "sparse_concept",
            "sparse": sparse,
            "areas": dictionary.therapeutic_areas(),
        }
    return payload


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/meta")
def meta() -> dict:
    return load_dictionary().meta


@app.post("/api/count")
def count(req: CountRequest) -> dict:
    return _run_ir(req.ir)


@app.post("/api/query")
def query(req: QueryRequest) -> dict:
    try:
        parsed = translate(req.message, req.cohort_state, load_dictionary())
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"translation failed: {exc}")
    result = _run_ir(parsed.ir)
    result["assistant_reply"] = parsed.assistant_reply
    # "what can I even ask?" — answer it instead of refusing. A sparse concept
    # already attached the same guide, so don't overwrite that reason.
    if parsed.show_coverage and "coverage" not in result:
        result["coverage"] = {
            "reason": "requested",
            "sparse": [],
            "areas": load_dictionary().therapeutic_areas(),
        }
    return result


@app.get("/api/coverage")
def coverage() -> dict:
    """Therapeutic areas this dataset can answer for, densest first."""
    return {"areas": load_dictionary().therapeutic_areas()}


@app.get("/api/dictionary/search")
def dictionary_search(
    domain: str = Query(pattern="^(condition|medication|observation)$"),
    q: str = Query(min_length=1),
    limit: int = Query(default=10, le=50),
) -> list:
    return load_dictionary().search(domain, q, limit=limit)
