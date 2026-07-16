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
from engine.ir import CriteriaIR, load_dictionary, validate_ir  # noqa: E402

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
    """Validate, strip erroneous criteria, count, and report issues."""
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
    return {
        "ir": clean.model_dump(),
        "issues": [i.model_dump() for i in issues],
        **result,
    }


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
    return result


@app.get("/api/dictionary/search")
def dictionary_search(
    domain: str = Query(pattern="^(condition|medication|observation)$"),
    q: str = Query(min_length=1),
    limit: int = Query(default=10, le=50),
) -> list:
    return load_dictionary().search(domain, q, limit=limit)
