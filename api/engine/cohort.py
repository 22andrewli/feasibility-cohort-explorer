"""count_cohort: validated IR -> patient count + breakdowns. Pure and LLM-free."""

from __future__ import annotations

import threading
from typing import Optional

import duckdb

from .ir import CriteriaIR, Dictionary, default_db_path, load_dictionary
from .sql import build_where

_conn_lock = threading.Lock()
_conns: dict = {}


def _connect(db_path: str) -> duckdb.DuckDBPyConnection:
    # read_only: required on Vercel's read-only function filesystem, and lets
    # multiple processes share the file.
    with _conn_lock:
        if db_path not in _conns:
            _conns[db_path] = duckdb.connect(db_path, read_only=True)
        return _conns[db_path]


def count_cohort(
    ir: CriteriaIR,
    db_path: Optional[str] = None,
    dictionary: Optional[Dictionary] = None,
) -> dict:
    """Returns {count, total, breakdown:{age_histogram, gender_split, top_conditions}}."""
    db_path = db_path or default_db_path()
    dictionary = dictionary or load_dictionary()
    where, params = build_where(ir, dictionary)
    base = _connect(db_path)
    with _conn_lock:
        con = base.cursor()  # cursors are cheap; the shared conn isn't thread-safe
    try:
        total = con.execute("SELECT count(*) FROM patients").fetchone()[0]
        count = con.execute(
            f"SELECT count(*) FROM patients p WHERE {where}", params
        ).fetchone()[0]

        age_rows = con.execute(
            f"""
            SELECT least(cast(floor(p.age / 10) AS INT) * 10, 90) AS bucket, count(*)
            FROM patients p WHERE {where}
            GROUP BY bucket ORDER BY bucket
            """,
            params,
        ).fetchall()
        age_histogram = [
            {"bucket": f"{b}-{b + 9}" if b < 90 else "90+", "count": n}
            for b, n in age_rows
        ]

        gender_rows = con.execute(
            f"SELECT p.gender, count(*) FROM patients p WHERE {where} GROUP BY p.gender",
            params,
        ).fetchall()
        gender_split = [{"gender": g, "count": n} for g, n in gender_rows]

        top_rows = con.execute(
            f"""
            SELECT n.description, count(DISTINCT c.pid) AS cnt
            FROM conditions c
            JOIN condition_names n ON n.code = c.code
            JOIN patients p ON p.pid = c.pid
            WHERE {where}
            GROUP BY n.description ORDER BY cnt DESC LIMIT 5
            """,
            params,
        ).fetchall()
        top_conditions = [{"condition": d, "count": n} for d, n in top_rows]
    finally:
        con.close()

    return {
        "count": count,
        "total": total,
        "breakdown": {
            "age_histogram": age_histogram,
            "gender_split": gender_split,
            "top_conditions": top_conditions,
        },
    }
