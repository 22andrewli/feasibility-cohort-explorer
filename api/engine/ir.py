"""Criteria IR — the validated intermediate representation between NL and SQL.

The LLM produces this JSON; nothing downstream of it involves a model.
Five criterion types (deliberately small): age, gender, condition, medication,
observation.

Terminology is two-tier:
  * condition.code   — ICD-10-CM (canonical vocabulary), prefix-aware (E11 covers E11.x)
  * medication.name  — canonical drug name from the NDC vocabulary
  * observation.code — LOINC code present in the dataset
Each canonical concept expands to the SNOMED/RxNorm codes actually present in
the Synthea data via the build-time crosswalk in dictionary.json.
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field
from typing_extensions import Annotated

NumOperator = Literal[">", ">=", "<", "<=", "=="]


class AgeCriterion(BaseModel):
    type: Literal["age"] = "age"
    operator: NumOperator
    value: int = Field(ge=0, le=120, description="Age in years")


class GenderCriterion(BaseModel):
    type: Literal["gender"] = "gender"
    value: Literal["M", "F"]


class ConditionCriterion(BaseModel):
    type: Literal["condition"] = "condition"
    code: str = Field(description="ICD-10-CM code, e.g. 'E11'. Prefix-aware.")
    label: str = Field(default="", description="Human-readable name for display")


class MedicationCriterion(BaseModel):
    type: Literal["medication"] = "medication"
    name: str = Field(description="Canonical drug name, e.g. 'Metformin'")
    status: Literal["active", "any"] = "any"


class ObservationCriterion(BaseModel):
    type: Literal["observation"] = "observation"
    code: str = Field(description="LOINC code, e.g. '4548-4'")
    operator: NumOperator
    value: float
    label: str = Field(default="", description="Human-readable name for display")


Criterion = Annotated[
    Union[
        AgeCriterion,
        GenderCriterion,
        ConditionCriterion,
        MedicationCriterion,
        ObservationCriterion,
    ],
    Field(discriminator="type"),
]


class CriteriaIR(BaseModel):
    inclusion: List[Criterion] = Field(default_factory=list)
    exclusion: List[Criterion] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    severity: Literal["error", "warning"]
    criterion: dict
    message: str


# --------------------------------------------------------------------------
# Dictionary (terminology layer)
# --------------------------------------------------------------------------

_NON_ALNUM = re.compile(r"[^a-z0-9 ]+")


def _norm(text: str) -> str:
    return _NON_ALNUM.sub(" ", text.lower()).strip()


class Dictionary:
    """Wraps dictionary.json: canonical vocab membership + dataset crosswalk."""

    def __init__(self, path: Union[str, Path]):
        with open(path) as f:
            d = json.load(f)
        self.meta = d["meta"]
        self._icd10: dict = d["conditions"]["vocab"]
        self._cond_mapped: dict = d["conditions"]["mapped"]
        self._drug_names = {_norm(n): n for n in d["medications"]["vocab"]}
        self._med_mapped = {_norm(n): v for n, v in d["medications"]["mapped"].items()}
        self._obs_mapped: dict = d["observations"]["mapped"]

    # -- conditions (ICD-10-CM, prefix-aware) ------------------------------
    def condition_name(self, code: str) -> Optional[str]:
        return self._icd10.get(code.upper())

    def condition_dataset_codes(self, code: str) -> List[str]:
        """Union of dataset codes mapped to `code` or any of its descendants.

        ICD-10-CM descendants of a 3-char root add a dot (E11 -> E11.9); deeper
        levels extend without further dots (E11.2 -> E11.21).
        """
        code = code.upper()
        prefix = code if "." in code else code + "."
        out: set = set()
        for mapped_code, entry in self._cond_mapped.items():
            if mapped_code == code or mapped_code.startswith(prefix):
                out.update(entry["dataset_codes"])
        return sorted(out)

    # -- medications (canonical drug names) --------------------------------
    def medication_canonical(self, name: str) -> Optional[str]:
        return self._drug_names.get(_norm(name))

    def medication_dataset_codes(self, name: str) -> List[str]:
        entry = self._med_mapped.get(_norm(name))
        return sorted(entry["dataset_codes"]) if entry else []

    # -- observations (LOINC, from data) ------------------------------------
    def observation_entry(self, code: str) -> Optional[dict]:
        return self._obs_mapped.get(code)

    # -- search (used by the AI layer's search_codes tool and the MCP server)
    def search(self, domain: str, query: str, limit: int = 10) -> List[dict]:
        q_tokens = set(_norm(query).split())
        if not q_tokens:
            return []

        def score(name: str) -> float:
            n_tokens = set(_norm(name).split())
            if not n_tokens:
                return 0.0
            overlap = len(q_tokens & n_tokens)
            if overlap == 0:
                # allow substring hits for single-token queries ("metform")
                nn = _norm(name)
                if any(t in nn for t in q_tokens if len(t) >= 4):
                    overlap = 0.5
            return overlap / len(q_tokens | n_tokens) if overlap else 0.0

        results: List[dict] = []
        if domain == "condition":
            for code, name in self._icd10.items():
                s = score(name)
                if s > 0:
                    entry = self._cond_mapped.get(code)
                    # roll up descendant patient counts for unmapped parents
                    patients = entry["patients"] if entry else self._rollup_patients(code)
                    results.append({"code": code, "name": name, "patients": patients,
                                    "score": s})
        elif domain == "medication":
            for norm_name, display in self._drug_names.items():
                s = score(display)
                if s > 0:
                    entry = self._med_mapped.get(norm_name)
                    results.append({"name": display,
                                    "patients": entry["patients"] if entry else 0,
                                    "score": s})
        elif domain == "observation":
            for code, entry in self._obs_mapped.items():
                s = score(entry["name"])
                if s > 0:
                    results.append({"code": code, "name": entry["name"],
                                    "units": entry.get("units"),
                                    "patients": entry["patients"], "score": s})
        else:
            raise ValueError(f"unknown domain: {domain}")

        # patients-in-dataset first within score bands, so the model prefers
        # concepts that actually exist in the data
        results.sort(key=lambda r: (-r["score"], -(r["patients"] or 0)))
        for r in results:
            r.pop("score")
        return results[:limit]

    def _rollup_patients(self, code: str) -> int:
        """Upper-bound patient count for an unmapped parent code (sum of descendants)."""
        prefix = code if "." in code else code + "."
        return sum(e["patients"] for c, e in self._cond_mapped.items()
                   if c == code or c.startswith(prefix))


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------

def validate_ir(ir: CriteriaIR, dictionary: Dictionary) -> List[ValidationIssue]:
    """Errors mean the IR must not run; warnings mean it runs but a criterion
    matches no patients in this synthetic dataset (honest zero)."""
    issues: List[ValidationIssue] = []
    for crit in [*ir.inclusion, *ir.exclusion]:
        c = crit.model_dump()
        if crit.type == "condition":
            if dictionary.condition_name(crit.code) is None:
                issues.append(ValidationIssue(
                    severity="error", criterion=c,
                    message=f"'{crit.code}' is not a valid ICD-10-CM code"))
            elif not dictionary.condition_dataset_codes(crit.code):
                issues.append(ValidationIssue(
                    severity="warning", criterion=c,
                    message=f"'{crit.code} {crit.label}' is a valid code but no "
                            f"patients in this synthetic dataset have it"))
        elif crit.type == "medication":
            if dictionary.medication_canonical(crit.name) is None:
                issues.append(ValidationIssue(
                    severity="error", criterion=c,
                    message=f"'{crit.name}' is not in the drug vocabulary"))
            elif not dictionary.medication_dataset_codes(crit.name):
                issues.append(ValidationIssue(
                    severity="warning", criterion=c,
                    message=f"'{crit.name}' is a known drug but no patients in "
                            f"this synthetic dataset take it"))
        elif crit.type == "observation":
            if dictionary.observation_entry(crit.code) is None:
                issues.append(ValidationIssue(
                    severity="error", criterion=c,
                    message=f"LOINC '{crit.code}' is not measured in this dataset"))
    return issues


# --------------------------------------------------------------------------
# Default resource locations (overridable for tests / deployment)
# --------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def default_db_path() -> str:
    return os.environ.get("COHORT_DB", str(_REPO_ROOT / "data" / "synthea.duckdb"))


def default_dictionary_path() -> str:
    return os.environ.get("COHORT_DICTIONARY", str(_REPO_ROOT / "data" / "dictionary.json"))


@lru_cache(maxsize=4)
def load_dictionary(path: Optional[str] = None) -> Dictionary:
    return Dictionary(path or default_dictionary_path())
