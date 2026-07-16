"""MCP server exposing the cohort engine — the same deterministic module the
web app uses, callable from any MCP client (e.g. Claude Desktop).

Run: python mcp_server/server.py   (stdio transport)
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "api"))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from engine.cohort import count_cohort  # noqa: E402
from engine.ir import CriteriaIR, load_dictionary, validate_ir  # noqa: E402

mcp = FastMCP(
    "feasibility-cohort-explorer",
    instructions=(
        "Cohort feasibility over a synthetic (Synthea) patient database. "
        "Use list_available_concepts to resolve clinical language to real codes "
        "(ICD-10-CM conditions, drug names, LOINC observations), then count_cohort "
        "with a Criteria IR. All data is synthetic — no real patients."
    ),
)


@mcp.tool()
def list_available_concepts(domain: str, search: str, limit: int = 10) -> list:
    """Search the terminology dictionary for real codes.

    Args:
        domain: 'condition' (ICD-10-CM), 'medication' (drug names), or
            'observation' (LOINC labs/vitals).
        search: clinical concept, e.g. 'type 2 diabetes' or 'metformin'.
        limit: max results.

    Returns matches with the number of patients in the dataset holding each
    concept (patients=0 means the code is valid but absent from this data).
    """
    return load_dictionary().search(domain, search, limit=limit)


@mcp.tool()
def count_cohort_tool(inclusion: list, exclusion: Optional[list] = None) -> dict:
    """Count patients matching inclusion/exclusion criteria.

    Each criterion is one of:
      {"type": "age", "operator": ">="|">"|"<="|"<"|"==", "value": <years>}
      {"type": "gender", "value": "M"|"F"}
      {"type": "condition", "code": "<ICD-10-CM>", "label": "<name>"}   # prefix-aware
      {"type": "medication", "name": "<drug name>", "status": "active"|"any"}
      {"type": "observation", "code": "<LOINC>", "operator": ..., "value": ..., "label": ...}

    Codes must come from list_available_concepts — never invented.
    Returns count, total population, breakdowns, and validation issues.
    """
    ir = CriteriaIR.model_validate({"inclusion": inclusion, "exclusion": exclusion or []})
    dictionary = load_dictionary()
    issues = validate_ir(ir, dictionary)
    if any(i.severity == "error" for i in issues):
        return {"error": "invalid criteria", "issues": [i.model_dump() for i in issues]}
    result = count_cohort(ir, dictionary=dictionary)
    result["issues"] = [i.model_dump() for i in issues]
    return result


if __name__ == "__main__":
    mcp.run()
