#!/usr/bin/env python3
"""Build the DuckDB database from Synthea CSV export.

Usage: python scripts/build_db.py <csv_dir> <output_db>
Example: python scripts/build_db.py output/csv data/synthea.duckdb

The schema is deliberately minimal so the file stays small (Vercel caps
uploaded files at 100MB): integer surrogate patient keys instead of UUIDs,
codes only in event tables, and human-readable names in tiny lookup tables.

Tables:
  patients            pid (int), gender, age, deceased
  conditions          pid, code (SNOMED)
  medications         pid, code (RxNorm), active (no STOP date)
  observations_latest pid, code (LOINC), value — latest numeric value per
                      (patient, code); the only shape the engine queries
  condition_names / medication_names / observation_names
                      code -> description (+units) lookups
"""

import sys
from pathlib import Path

import duckdb


def build(csv_dir: str, output_db: str) -> None:
    csv = Path(csv_dir)
    out = Path(output_db)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()

    con = duckdb.connect(str(out))
    con.execute("PRAGMA threads=8")

    print("Loading patients (integer surrogate keys)...")
    con.execute(f"""
        CREATE TABLE patients AS
        SELECT
            row_number() OVER (ORDER BY Id) AS pid,
            Id AS uuid,
            GENDER AS gender,
            date_diff('year', BIRTHDATE, coalesce(DEATHDATE, current_date)) AS age,
            (DEATHDATE IS NOT NULL) AS deceased
        FROM read_csv_auto('{csv / "patients.csv"}', header=true)
    """)
    con.execute("CREATE TEMP TABLE pid_map AS SELECT uuid, pid FROM patients")

    print("Loading conditions...")
    con.execute(f"""
        CREATE TEMP TABLE _cond_raw AS
        SELECT PATIENT AS uuid, CAST(CODE AS VARCHAR) AS code, DESCRIPTION AS description
        FROM read_csv_auto('{csv / "conditions.csv"}', header=true,
                           types={{'CODE': 'VARCHAR'}})
    """)
    con.execute("""
        CREATE TABLE conditions AS
        SELECT DISTINCT m.pid, c.code
        FROM _cond_raw c JOIN pid_map m USING (uuid)
    """)
    con.execute("""
        CREATE TABLE condition_names AS
        SELECT code, any_value(description) AS description
        FROM _cond_raw GROUP BY code
    """)
    con.execute("DROP TABLE _cond_raw")

    print("Loading medications...")
    con.execute(f"""
        CREATE TEMP TABLE _med_raw AS
        SELECT PATIENT AS uuid, CAST(CODE AS VARCHAR) AS code,
               DESCRIPTION AS description, STOP AS stop
        FROM read_csv_auto('{csv / "medications.csv"}', header=true,
                           types={{'CODE': 'VARCHAR'}})
    """)
    # active = any dispense of this drug with no stop date
    con.execute("""
        CREATE TABLE medications AS
        SELECT m.pid, r.code, bool_or(r.stop IS NULL) AS active
        FROM _med_raw r JOIN pid_map m USING (uuid)
        GROUP BY m.pid, r.code
    """)
    con.execute("""
        CREATE TABLE medication_names AS
        SELECT code, any_value(description) AS description
        FROM _med_raw GROUP BY code
    """)
    con.execute("DROP TABLE _med_raw")

    print("Loading observations (latest numeric value per patient+code)...")
    con.execute(f"""
        CREATE TEMP TABLE _obs_latest AS
        SELECT uuid, code, description, value, units FROM (
            SELECT PATIENT AS uuid, CAST(CODE AS VARCHAR) AS code,
                   DESCRIPTION AS description,
                   TRY_CAST(VALUE AS DOUBLE) AS value,
                   UNITS AS units,
                   row_number() OVER (PARTITION BY PATIENT, CODE ORDER BY DATE DESC) AS rn
            FROM read_csv_auto('{csv / "observations.csv"}', header=true,
                               types={{'CODE': 'VARCHAR', 'VALUE': 'VARCHAR'}})
            WHERE TYPE = 'numeric'
        ) WHERE rn = 1 AND value IS NOT NULL
    """)
    con.execute("""
        CREATE TABLE observations_latest AS
        SELECT m.pid, o.code, o.value
        FROM _obs_latest o JOIN pid_map m USING (uuid)
    """)
    con.execute("""
        CREATE TABLE observation_names AS
        SELECT code, any_value(description) AS description, any_value(units) AS units
        FROM _obs_latest GROUP BY code
    """)
    con.execute("DROP TABLE _obs_latest")

    # uuid no longer needed once event tables are keyed by pid
    con.execute("ALTER TABLE patients DROP COLUMN uuid")

    for table in ("patients", "conditions", "medications", "observations_latest",
                  "condition_names", "medication_names", "observation_names"):
        n = con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        print(f"  {table}: {n:,} rows")

    con.close()
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
