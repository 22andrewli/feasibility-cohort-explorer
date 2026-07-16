#!/usr/bin/env python3
"""Build data/dictionary.json — the terminology layer for the cohort engine.

Usage: python scripts/build_dictionary.py <db_path> <vocab_dir> <output_json>
Example: python scripts/build_dictionary.py data/synthea.duckdb data/vocab data/dictionary.json

Two-tier design:
  * Canonical vocabulary (what the AI grounds to, and what validation accepts):
      - conditions:  ICD-10-CM codes  (data/vocab/icd10cm_hierarchy.json)
      - medications: distinct drug names from NDC products (data/vocab/ndc_codes.json)
      - observations: LOINC codes actually present in the Synthea data
  * Crosswalk (how a canonical concept reaches the data): normalized-name matching
    from vocabulary entries to the SNOMED/RxNorm concepts present in the dataset.

Output schema:
{
  "meta": {"population": int, "generated_at": iso8601},
  "conditions": {
      "vocab": {icd10_code: name, ...},                      # full ICD-10-CM (validation)
      "mapped": {icd10_code: {"name", "dataset_codes": [snomed...], "patients": int}}
  },
  "medications": {
      "vocab": [drug_name, ...],                              # distinct NDC drug names
      "mapped": {drug_name: {"dataset_codes": [rxnorm...], "patients": int}}
  },
  "observations": {
      "mapped": {loinc: {"name", "units", "patients": int}}   # vocab == mapped (from data)
  }
}
"""

import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

STOPWORDS = {
    "of", "the", "and", "or", "in", "with", "without", "due", "to", "by",
    "unspecified", "other", "nos", "nec", "disorder", "disease", "finding",
    "situation", "history",
}

# Synthea condition descriptions end in a semantic tag like "(disorder)"
TAG_RE = re.compile(r"\((disorder|finding|situation|problem)\)\s*$")
NON_ALNUM = re.compile(r"[^a-z0-9 ]+")

# Curated overrides for high-frequency Synthea concepts whose ICD-10-CM
# equivalent differs lexically (token matching can't bridge them). Keyed by
# the Synthea DESCRIPTION; values are ICD-10-CM codes.
CONDITION_OVERRIDES = {
    "Viral sinusitis (disorder)": "J01.90",          # Acute sinusitis, unspecified
    "Streptococcal sore throat (disorder)": "J02.0", # Streptococcal pharyngitis
}


def norm_tokens(text: str) -> frozenset:
    text = TAG_RE.sub("", text.lower())
    text = NON_ALNUM.sub(" ", text)
    return frozenset(t for t in text.split() if t and t not in STOPWORDS)


def norm_str(text: str) -> str:
    return NON_ALNUM.sub(" ", text.lower()).strip()


def flatten_icd10(nodes, out):
    for node in nodes:
        out[node["code"]] = node["name"]
        if node.get("children"):
            flatten_icd10(node["children"], out)


def jaccard(a: frozenset, b: frozenset) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def build(db_path: str, vocab_dir: str, output_json: str) -> None:
    vocab = Path(vocab_dir)
    con = duckdb.connect(db_path, read_only=True)

    population = con.execute("SELECT count(*) FROM patients").fetchone()[0]

    # ---- Load canonical vocabularies ------------------------------------
    print("Loading ICD-10-CM hierarchy...")
    with open(vocab / "icd10cm_hierarchy.json") as f:
        icd10_flat: dict = {}
        flatten_icd10(json.load(f)["icd10cm"]["codes"], icd10_flat)
    print(f"  {len(icd10_flat):,} ICD-10-CM codes")

    print("Loading NDC products (dedupe to drug names)...")
    with open(vocab / "ndc_codes.json") as f:
        ndc = json.load(f)
    # Case-insensitive dedupe: "Metformin", "METFORMIN", "metformin" are one
    # concept. Canonical form is the normalized name in title case.
    by_norm: dict = {}
    for e in ndc:
        raw = e.get("name", "").strip()
        if not raw:
            continue
        n = norm_str(raw)
        if len(n) >= 4 and n not in by_norm:
            by_norm[n] = n.title()
    drug_names = sorted(by_norm.values())
    print(f"  {len(drug_names):,} distinct drug names")

    # ---- Dataset concepts ------------------------------------------------
    ds_conditions = con.execute("""
        SELECT n.code, n.description, count(DISTINCT c.pid)
        FROM condition_names n JOIN conditions c USING (code)
        GROUP BY n.code, n.description
    """).fetchall()
    ds_medications = con.execute("""
        SELECT n.code, n.description, count(DISTINCT m.pid)
        FROM medication_names n JOIN medications m USING (code)
        GROUP BY n.code, n.description
    """).fetchall()
    ds_observations = con.execute("""
        SELECT n.code, n.description, n.units, count(DISTINCT o.pid)
        FROM observation_names n JOIN observations_latest o USING (code)
        GROUP BY n.code, n.description, n.units
    """).fetchall()
    print(f"Dataset concepts: {len(ds_conditions)} conditions, "
          f"{len(ds_medications)} medications, {len(ds_observations)} numeric observations")

    # ---- Crosswalk: dataset condition (SNOMED) -> best ICD-10 code -------
    print("Crosswalking conditions (SNOMED descriptions -> ICD-10-CM)...")
    icd10_tokens = {code: norm_tokens(name) for code, name in icd10_flat.items()}
    cond_map: dict = defaultdict(lambda: {"dataset_codes": [], "patients": 0})
    unmatched_conditions = []
    for code, desc, patients in ds_conditions:
        if desc in CONDITION_OVERRIDES:
            override = CONDITION_OVERRIDES[desc]
            if override in icd10_flat:
                cond_map[override]["dataset_codes"].append(code)
                continue
        toks = norm_tokens(desc)
        best_code, best_score = None, 0.0
        for icode, itoks in icd10_tokens.items():
            s = jaccard(toks, itoks)
            if s > best_score or (s == best_score and best_code and len(icode) < len(best_code)):
                best_code, best_score = icode, s
        if best_code and best_score >= 0.5:
            cond_map[best_code]["dataset_codes"].append(code)
        else:
            unmatched_conditions.append((desc, patients, best_code, round(best_score, 2)))

    # ---- Crosswalk: NDC drug names -> dataset medications (RxNorm) -------
    print("Crosswalking medications (NDC drug names -> RxNorm descriptions)...")
    ds_med_norm = [(code, norm_str(desc), patients) for code, desc, patients in ds_medications]
    med_map: dict = {}
    for name in drug_names:
        n = norm_str(name)
        if len(n) < 4:
            continue
        hits = [code for code, ndesc, _ in ds_med_norm if n in ndesc]
        if hits:
            med_map[name] = {"dataset_codes": sorted(set(hits))}

    # ---- Patient counts per canonical entry ------------------------------
    def counts_for(table: str, mapping: dict) -> None:
        rows = [(canon, dc) for canon, entry in mapping.items()
                for dc in entry["dataset_codes"]]
        if not rows:
            return
        con.execute("CREATE OR REPLACE TEMP TABLE _map (canon VARCHAR, code VARCHAR)")
        con.executemany("INSERT INTO _map VALUES (?, ?)", rows)
        for canon, n in con.execute(f"""
            SELECT m.canon, count(DISTINCT t.pid)
            FROM _map m JOIN {table} t ON t.code = m.code GROUP BY m.canon
        """).fetchall():
            mapping[canon]["patients"] = n

    # counts need a writable temp table -> reopen read-only connection workaround:
    con.close()
    con = duckdb.connect(db_path, read_only=True)
    counts_for("conditions", cond_map)
    counts_for("medications", med_map)

    for code in cond_map:
        cond_map[code]["name"] = icd10_flat[code]
        cond_map[code]["dataset_codes"] = sorted(set(cond_map[code]["dataset_codes"]))

    obs_map = {
        code: {"name": desc, "units": units, "patients": patients}
        for code, desc, units, patients in ds_observations
    }

    dictionary = {
        "meta": {
            "population": population,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "conditions": {"vocab": icd10_flat, "mapped": dict(cond_map)},
        "medications": {"vocab": drug_names, "mapped": med_map},
        "observations": {"mapped": obs_map},
    }

    out = Path(output_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        json.dump(dictionary, f)
    print(f"Wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")
    print(f"Mapped: {len(cond_map)} ICD-10 condition codes, {len(med_map)} drug names, "
          f"{len(obs_map)} observations")

    if unmatched_conditions:
        unmatched_conditions.sort(key=lambda x: -x[1])
        print(f"\nUnmatched dataset conditions ({len(unmatched_conditions)}), by patient count:")
        for desc, patients, near, score in unmatched_conditions[:20]:
            print(f"  {patients:>7,}  {desc}  (nearest {near} @ {score})")

    con.close()


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2], sys.argv[3])
