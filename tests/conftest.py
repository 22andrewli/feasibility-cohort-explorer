import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "api"))

from engine.ir import Dictionary  # noqa: E402

# Tests run against the 1K-patient smoke artifacts so they stay fast and
# deterministic regardless of the size of the production dataset.
SMOKE_DB = REPO / "data" / "synthea_smoke.duckdb"
SMOKE_DICT = REPO / "data" / "dictionary_smoke.json"


@pytest.fixture(scope="session")
def db_path() -> str:
    if not SMOKE_DB.exists():
        pytest.skip("smoke DB missing — run scripts/build_db.py on a 1K Synthea export")
    return str(SMOKE_DB)


@pytest.fixture(scope="session")
def dictionary() -> Dictionary:
    if not SMOKE_DICT.exists():
        pytest.skip("smoke dictionary missing — run scripts/build_dictionary.py")
    return Dictionary(SMOKE_DICT)
