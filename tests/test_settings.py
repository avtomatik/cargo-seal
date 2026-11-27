import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from openpyxl import Workbook
from sqlalchemy import text

from cargo_seal.persistence.database import make_engine, require_current_schema
from cargo_seal.persistence.models import Base
from cargo_seal.report_xlsx import safe_row
from cargo_seal.settings import Settings, load_settings


def test_config_relative_to_toml(tmp_path, monkeypatch):
    directory = tmp_path / "configuration with spaces"
    directory.mkdir()
    config = directory / "settings.toml"
    config.write_text(
        '[storage]\ndatabase_url = "sqlite:///../var/db.sqlite3"\nreport_dir = "../var/reports"\n'
    )
    monkeypatch.chdir(tmp_path)
    settings = load_settings(config)
    assert settings.database_url == f"sqlite:///{tmp_path / 'var/db.sqlite3'}"
    assert settings.report_dir == tmp_path / "var/reports"


def test_unknown_config_key(tmp_path):
    config = tmp_path / "settings.toml"
    config.write_text(
        '[storage]\ndatabase_url = "sqlite:///:memory:"\nreport_dir = "reports"\nunknown = true\n'
    )
    with pytest.raises(ValueError, match="Unknown"):
        load_settings(config)


@pytest.mark.parametrize(
    "overrides",
    [{"hour": 24}, {"minute": -1}, {"poll_seconds": 0}, {"max_bill_rows": -1}],
)
def test_invalid_settings(tmp_path, overrides):
    with pytest.raises(ValueError):
        Settings("sqlite:///:memory:", tmp_path, **overrides)


def test_schema_current_and_foreign_keys(runtime):
    with runtime.engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        assert connection.scalar(text("PRAGMA journal_mode")) == "wal"
        assert (
            compare_metadata(
                MigrationContext.configure(connection), Base.metadata
            )
            == []
        )


def test_requires_migration():
    engine = make_engine("sqlite:///:memory:")
    try:
        with pytest.raises(RuntimeError, match="db upgrade"):
            require_current_schema(engine)
    finally:
        engine.dispose()


def test_export_formula_injection():
    book = Workbook()
    safe_row(book.active, ["=2+3", "+2", "@example", "00001"])
    assert all(cell.data_type == "s" for cell in book.active[1])
    book.close()
