"""NL + current cohort state -> validated Criteria IR, via the Anthropic API.

The model never writes SQL and never invents codes: it resolves clinical
language through the `search_codes` tool (backed by the build-time dictionary),
returns a CriteriaIR as structured output, and the server re-validates every
code before anything touches the database.
"""

from __future__ import annotations

import json
from typing import List, Optional

import anthropic
from pydantic import BaseModel, Field

from engine.ir import CriteriaIR, Dictionary

MODEL = "claude-opus-4-8"
MAX_TOOL_ROUNDS = 8


class QueryResult(BaseModel):
    """What the model returns each turn: the full updated IR + a short reply."""

    ir: CriteriaIR = Field(description="The complete updated cohort definition")
    assistant_reply: str = Field(
        description="1-3 sentences: confirm what was understood/changed, in plain "
        "language. Mention concepts that could not be found. Do not state the "
        "patient count — the engine computes and displays it."
    )
    show_coverage: bool = Field(
        default=False,
        description="True when the app should display its therapeutic-area "
        "coverage table: either the user asked what this dataset contains / what "
        "they can query, or they asked for a clinical concept that this dataset "
        "turned out not to have.",
    )


SYSTEM_PROMPT = """You are the translation layer of a clinical cohort feasibility tool. \
Researchers describe inclusion/exclusion criteria in plain English; you maintain a \
structured cohort definition (Criteria IR) over a synthetic patient database.

Each request gives you the CURRENT cohort definition and the user's new message. \
Return the COMPLETE updated definition: apply additions, removals, and modifications \
the user asks for, and keep everything else unchanged.

Criterion types (the only five that exist):
- age: {type:"age", operator:">="|">"|"<="|"<"|"==", value:<years>}
- gender: {type:"gender", value:"M"|"F"}
- condition: {type:"condition", code:<ICD-10-CM>, label:<name>} — prefix-aware \
(e.g. E11 covers all E11.x subcodes)
- medication: {type:"medication", name:<canonical drug name>, status:"active"|"any"}
- observation: {type:"observation", code:<LOINC>, operator, value, label} — compares \
the patient's latest measured value

Grounding rules (critical):
1. For EVERY clinical concept the user mentions (diseases, drugs, labs), call \
search_codes to find the real code before adding a criterion. Never write a code or \
drug name from memory.
2. Prefer results with the highest patient count when several are clinically \
equivalent; prefer a parent ICD-10 code (e.g. E11) over a narrow subcode unless the \
user is specific.
3. If search returns nothing suitable, do not invent a criterion — explain in \
assistant_reply that the concept isn't available in this dataset, and set \
show_coverage=true so the user can see what this dataset does cover.
4. "Kidney failure"/"renal failure" style phrasing: search for it; end stage renal \
disease is N18.6 only if search confirms it.
5. Medication status: use "active" only when the user says currently/actively taking; \
otherwise "any".

Dataset-coverage questions are legitimate — do not refuse them. When the user asks what \
this dataset contains, what they can query, or for an overview by therapeutic area: set \
show_coverage=true, return the current cohort definition UNCHANGED, and give a one-line \
reply pointing them at the coverage table the app displays. Do not try to enumerate the \
dataset yourself in prose, and do not claim you are unable to answer.

This is a general-population synthetic dataset, so coverage is uneven: common primary-care \
conditions are well represented while many specialist areas are absent. When search_codes \
shows the concept the user asked for has no patients (or only a handful), say so plainly \
and briefly and set show_coverage=true — the app then shows them which areas are well \
covered. Do not apologize at length, and do not silently substitute a different concept \
they did not ask for.

Keep assistant_reply short and concrete. If the request is ambiguous, make the most \
reasonable choice and say what you assumed."""


SEARCH_CODES_TOOL = {
    "name": "search_codes",
    "description": (
        "Search the terminology dictionary for real codes. domain='condition' "
        "searches ICD-10-CM diagnoses; 'medication' searches drug names; "
        "'observation' searches lab/vital measurements (LOINC). Returns matches "
        "with the number of patients in the dataset that have each concept "
        "(patients=0 means valid concept, but nobody in this synthetic dataset)."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "domain": {"type": "string", "enum": ["condition", "medication", "observation"]},
            "query": {"type": "string", "description": "Clinical concept, e.g. 'type 2 diabetes'"},
        },
        "required": ["domain", "query"],
        "additionalProperties": False,
    },
}


def translate(
    message: str,
    cohort_state: Optional[CriteriaIR],
    dictionary: Dictionary,
    client: Optional[anthropic.Anthropic] = None,
) -> QueryResult:
    client = client or anthropic.Anthropic()
    state_json = (cohort_state or CriteriaIR()).model_dump_json()

    messages: List[dict] = [
        {
            "role": "user",
            "content": (
                f"CURRENT cohort definition:\n{state_json}\n\n"
                f"User message:\n{message}"
            ),
        }
    ]

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.messages.parse(
            model=MODEL,
            max_tokens=4096,
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }],
            thinking={"type": "adaptive"},
            tools=[SEARCH_CODES_TOOL],
            messages=messages,
            output_format=QueryResult,
        )

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    try:
                        results = dictionary.search(
                            block.input["domain"], block.input["query"], limit=10
                        )
                        content = json.dumps(results)
                        is_error = False
                    except Exception as exc:  # bad domain etc.
                        content, is_error = f"search error: {exc}", True
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": content,
                        "is_error": is_error,
                    })
            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})
            continue

        if response.parsed_output is not None:
            return response.parsed_output
        raise RuntimeError(f"model returned no parsable output (stop: {response.stop_reason})")

    raise RuntimeError("tool loop exceeded MAX_TOOL_ROUNDS without a final answer")
