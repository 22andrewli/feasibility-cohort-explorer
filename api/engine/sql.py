"""Deterministic IR -> parameterized DuckDB SQL. No LLM anywhere near this.

Every user-influenced value is bound as a parameter; code lists come from the
dictionary crosswalk, never from free text.
"""

from __future__ import annotations

from typing import List, Tuple

from .ir import (
    AgeCriterion,
    ConditionCriterion,
    CriteriaIR,
    Dictionary,
    GenderCriterion,
    MedicationCriterion,
    ObservationCriterion,
)

_ALLOWED_OPS = {">", ">=", "<", "<=", "=="}


def _op(operator: str) -> str:
    if operator not in _ALLOWED_OPS:
        raise ValueError(f"operator not allowed: {operator!r}")
    return "=" if operator == "==" else operator


def _placeholders(n: int) -> str:
    return ", ".join(["?"] * n)


def _criterion_clause(crit, dictionary: Dictionary) -> Tuple[str, list]:
    if isinstance(crit, AgeCriterion):
        return f"p.age {_op(crit.operator)} ?", [crit.value]

    if isinstance(crit, GenderCriterion):
        return "p.gender = ?", [crit.value]

    if isinstance(crit, ConditionCriterion):
        codes = dictionary.condition_dataset_codes(crit.code)
        if not codes:
            return "FALSE", []  # valid code, nothing mapped -> honest zero
        return (
            f"EXISTS (SELECT 1 FROM conditions c "
            f"WHERE c.pid = p.pid AND c.code IN ({_placeholders(len(codes))}))",
            codes,
        )

    if isinstance(crit, MedicationCriterion):
        codes = dictionary.medication_dataset_codes(crit.name)
        if not codes:
            return "FALSE", []
        active = " AND m.active" if crit.status == "active" else ""
        return (
            f"EXISTS (SELECT 1 FROM medications m "
            f"WHERE m.pid = p.pid AND m.code IN ({_placeholders(len(codes))}){active})",
            codes,
        )

    if isinstance(crit, ObservationCriterion):
        return (
            f"EXISTS (SELECT 1 FROM observations_latest o "
            f"WHERE o.pid = p.pid AND o.code = ? AND o.value {_op(crit.operator)} ?)",
            [crit.code, crit.value],
        )

    raise ValueError(f"unknown criterion type: {type(crit).__name__}")


def build_where(ir: CriteriaIR, dictionary: Dictionary) -> Tuple[str, list]:
    """Return (where_clause, params) selecting cohort patients from `patients p`."""
    clauses: List[str] = []
    params: list = []
    for crit in ir.inclusion:
        sql, p = _criterion_clause(crit, dictionary)
        clauses.append(sql)
        params.extend(p)
    for crit in ir.exclusion:
        sql, p = _criterion_clause(crit, dictionary)
        clauses.append(f"NOT ({sql})")
        params.extend(p)
    return (" AND ".join(clauses) if clauses else "TRUE"), params
