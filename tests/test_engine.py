import duckdb
import pytest

from engine.cohort import count_cohort
from engine.ir import CriteriaIR, icd10_area, sparse_concepts, validate_ir
from engine.sql import _op, build_where


def run(ir: CriteriaIR, db_path, dictionary) -> dict:
    return count_cohort(ir, db_path=db_path, dictionary=dictionary)


def direct(db_path: str, sql: str, params=()) -> int:
    con = duckdb.connect(db_path, read_only=True)
    try:
        return con.execute(sql, list(params)).fetchone()[0]
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Counting
# ---------------------------------------------------------------------------

def test_empty_ir_counts_everyone(db_path, dictionary):
    result = run(CriteriaIR(), db_path, dictionary)
    assert result["count"] == result["total"] > 0


def test_age_filter_matches_direct_sql(db_path, dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "age", "operator": ">=", "value": 60}]}
    )
    expected = direct(db_path, "SELECT count(*) FROM patients WHERE age >= 60")
    assert run(ir, db_path, dictionary)["count"] == expected


def test_gender_split_sums_to_total(db_path, dictionary):
    result = run(CriteriaIR(), db_path, dictionary)
    assert sum(g["count"] for g in result["breakdown"]["gender_split"]) == result["total"]


def test_condition_counts_distinct_patients(db_path, dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "Type 2 diabetes"}]}
    )
    codes = dictionary.condition_dataset_codes("E11")
    assert codes, "E11 should map to dataset codes in the smoke data"
    ph = ", ".join(["?"] * len(codes))
    expected = direct(
        db_path,
        f"SELECT count(DISTINCT pid) FROM conditions WHERE code IN ({ph})",
        codes,
    )
    assert run(ir, db_path, dictionary)["count"] == expected > 0


def test_exclusion_reduces_count(db_path, dictionary):
    base = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}]}
    )
    with_excl = CriteriaIR.model_validate(
        {
            "inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}],
            "exclusion": [{"type": "condition", "code": "N18.6", "label": "ESRD"}],
        }
    )
    n_base = run(base, db_path, dictionary)["count"]
    n_excl = run(with_excl, db_path, dictionary)["count"]
    assert 0 < n_excl <= n_base


def test_active_medication_is_subset_of_any(db_path, dictionary):
    any_ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "medication", "name": "Metformin", "status": "any"}]}
    )
    active_ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "medication", "name": "Metformin", "status": "active"}]}
    )
    n_any = run(any_ir, db_path, dictionary)["count"]
    n_active = run(active_ir, db_path, dictionary)["count"]
    assert 0 <= n_active <= n_any
    assert n_any > 0


def test_observation_threshold(db_path, dictionary):
    ir = CriteriaIR.model_validate(
        {
            "inclusion": [
                {"type": "observation", "code": "4548-4", "operator": ">",
                 "value": 7.0, "label": "HbA1c > 7"}
            ]
        }
    )
    expected = direct(
        db_path,
        "SELECT count(DISTINCT pid) FROM observations_latest "
        "WHERE code = '4548-4' AND value > 7.0",
    )
    assert run(ir, db_path, dictionary)["count"] == expected > 0


def test_demo_scenario_combined(db_path, dictionary):
    """The spec's demo sentence: over 60, T2DM, on metformin, excluding ESRD."""
    ir = CriteriaIR.model_validate(
        {
            "inclusion": [
                {"type": "age", "operator": ">=", "value": 60},
                {"type": "condition", "code": "E11", "label": "Type 2 diabetes"},
                {"type": "medication", "name": "Metformin", "status": "any"},
            ],
            "exclusion": [{"type": "condition", "code": "N18.6", "label": "ESRD"}],
        }
    )
    result = run(ir, db_path, dictionary)
    assert 0 < result["count"] < result["total"]
    assert result["breakdown"]["top_conditions"]
    # everyone in cohort is 60+, so no bucket below 60
    assert all(int(b["bucket"].split("-")[0].rstrip("+")) >= 60
               for b in result["breakdown"]["age_histogram"])


def test_icd10_prefix_expansion(dictionary):
    parent = set(dictionary.condition_dataset_codes("N18"))
    child = set(dictionary.condition_dataset_codes("N18.6"))
    assert child and child <= parent
    # 3-char prefix must not leak into sibling roots (e.g. N1 -> nothing)
    assert dictionary.condition_dataset_codes("N1") == []


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def test_unknown_icd10_code_is_error(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "ZZ99.99", "label": "bogus"}]}
    )
    issues = validate_ir(ir, dictionary)
    assert any(i.severity == "error" for i in issues)


def test_valid_but_unmapped_code_is_warning(dictionary):
    # A00 (Cholera) is valid ICD-10-CM but absent from Synthea data
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "A00", "label": "Cholera"}]}
    )
    issues = validate_ir(ir, dictionary)
    assert issues and issues[0].severity == "warning"


def test_unmapped_condition_counts_zero(db_path, dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "A00", "label": "Cholera"}]}
    )
    assert run(ir, db_path, dictionary)["count"] == 0


def test_unknown_drug_is_error(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "medication", "name": "unobtainium"}]}
    )
    issues = validate_ir(ir, dictionary)
    assert any(i.severity == "error" for i in issues)


def test_clean_ir_has_no_issues(dictionary):
    ir = CriteriaIR.model_validate(
        {
            "inclusion": [
                {"type": "age", "operator": ">=", "value": 60},
                {"type": "condition", "code": "E11", "label": "T2DM"},
                {"type": "medication", "name": "Metformin"},
                {"type": "observation", "code": "4548-4", "operator": ">", "value": 7.0},
            ]
        }
    )
    assert validate_ir(ir, dictionary) == []


# ---------------------------------------------------------------------------
# Coverage — therapeutic areas + sparse-concept detection
#
# Assertions are about mechanism and shape, never production patient counts:
# this suite runs on the 1K smoke dataset, whose counts are ~100x smaller.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code,expected", [
    ("A41", "Infectious disease"),
    ("C71", "Oncology"),
    ("D07.5", "Oncology"),      # D00-D49 is neoplasms...
    ("D64.9", "Hematology"),    # ...D50+ is blood
    ("E11", "Metabolic / endocrine"),
    ("H40", "Eye"),             # H00-H59 is eye...
    ("H66.9", "ENT"),           # ...H60+ is ear
    ("I10", "Cardiovascular"),
    ("S62.3", "Injury / trauma"),
    ("Z68", "Other / health status"),
])
def test_icd10_area_chapter_boundaries(code, expected):
    assert icd10_area(code) == expected


def test_prediabetes_override_beats_its_chapter():
    # R73.03 is chaptered under R (symptoms), which reads wrong in a
    # therapeutic-area list — AREA_OVERRIDES reassigns it.
    assert icd10_area("R73.0") == "Symptoms & findings"
    assert icd10_area("R73.03") == "Metabolic / endocrine"


def test_therapeutic_areas_shape_and_ordering(dictionary):
    areas = dictionary.therapeutic_areas()
    assert areas
    for a in areas:
        assert a["conditions"], f"{a['area']} has no conditions"
        assert len(a["conditions"]) <= 3
        assert a["code_count"] >= len(a["conditions"])
        # conditions within an area are densest-first
        counts = [c["patients"] for c in a["conditions"]]
        assert counts == sorted(counts, reverse=True)
    # areas are ordered by their most common condition
    tops = [a["conditions"][0]["patients"] for a in areas]
    assert tops == sorted(tops, reverse=True)


def test_therapeutic_areas_place_diabetes_in_metabolic(dictionary):
    metabolic = next(a for a in dictionary.therapeutic_areas()
                     if a["area"] == "Metabolic / endocrine")
    assert metabolic["code_count"] > 0


def test_therapeutic_areas_memoized(dictionary):
    assert dictionary.therapeutic_areas() is dictionary.therapeutic_areas()


def test_concept_patients_matches_dictionary(dictionary):
    crit = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}]}
    ).inclusion[0]
    assert dictionary.concept_patients(crit) > 0


def test_concept_patients_zero_for_valid_but_absent_code(dictionary):
    crit = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "A00", "label": "Cholera"}]}
    ).inclusion[0]
    assert dictionary.concept_patients(crit) == 0


def test_concept_patients_none_for_age_and_gender(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "age", "operator": ">=", "value": 60},
                       {"type": "gender", "value": "F"}]}
    )
    assert all(dictionary.concept_patients(c) is None for c in ir.inclusion)


def test_sparse_concepts_flags_absent_condition(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "A00", "label": "Cholera"}]}
    )
    sparse = sparse_concepts(ir, dictionary)
    assert len(sparse) == 1
    assert sparse[0]["patients"] == 0
    assert "A00" in sparse[0]["label"]


def test_sparse_concepts_ignores_well_covered_concept(dictionary):
    # E11 is the densest condition in the smoke data; threshold below it.
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}]}
    )
    assert sparse_concepts(ir, dictionary, threshold=10) == []


def test_sparse_concepts_ignores_exclusions(dictionary):
    # A sparse exclusion removes almost nobody — the cohort is still answerable,
    # so it must not trigger the coverage guide.
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}],
         "exclusion": [{"type": "condition", "code": "A00", "label": "Cholera"}]}
    )
    assert sparse_concepts(ir, dictionary, threshold=10) == []


def test_sparse_concepts_ignores_age_and_gender_only(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "age", "operator": ">=", "value": 60},
                       {"type": "gender", "value": "F"}]}
    )
    assert sparse_concepts(ir, dictionary) == []


def test_sparse_concepts_flags_unknown_medication(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "medication", "name": "Pembrolizumab"}]}
    )
    sparse = sparse_concepts(ir, dictionary)
    assert len(sparse) == 1 and sparse[0]["patients"] == 0


def test_sparse_concepts_threshold_is_inclusive_boundary(dictionary):
    ir = CriteriaIR.model_validate(
        {"inclusion": [{"type": "condition", "code": "E11", "label": "T2DM"}]}
    )
    n = dictionary.concept_patients(ir.inclusion[0])
    assert sparse_concepts(ir, dictionary, threshold=n) == []       # not < n
    assert len(sparse_concepts(ir, dictionary, threshold=n + 1)) == 1


# ---------------------------------------------------------------------------
# SQL safety
# ---------------------------------------------------------------------------

def test_operator_whitelist():
    with pytest.raises(ValueError):
        _op("; DROP TABLE patients; --")


def test_ir_rejects_bad_operator():
    with pytest.raises(Exception):
        CriteriaIR.model_validate(
            {"inclusion": [{"type": "age", "operator": "LIKE", "value": 60}]}
        )


def test_all_values_parameterized(dictionary):
    ir = CriteriaIR.model_validate(
        {
            "inclusion": [
                {"type": "age", "operator": ">=", "value": 60},
                {"type": "condition", "code": "E11", "label": "x"},
            ]
        }
    )
    where, params = build_where(ir, dictionary)
    assert "60" not in where          # value is bound, not interpolated
    assert where.count("?") == len(params)
