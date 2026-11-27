from pathlib import Path

import pytest

from cargo_seal.persistence.database import upgrade
from cargo_seal.runtime import Runtime
from cargo_seal.settings import Settings

FORMS = Path(__file__).resolve().parents[1] / "fixtures/forms"


@pytest.fixture
def runtime(tmp_path):
    r = Runtime(
        Settings(f"sqlite:///{tmp_path / 'db.sqlite3'}", tmp_path / "reports")
    )
    upgrade(r.engine)
    yield r
    r.close()


@pytest.fixture
def workbook_bytes():
    return (FORMS / "declaration-v22.xlsx").read_bytes()
