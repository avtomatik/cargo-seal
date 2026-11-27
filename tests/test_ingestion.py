from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from cargo_seal.fixtures import generate_forms
from cargo_seal.ingestion.excel import InvalidWorkbook, UploadTooLarge, parse_workbook
from cargo_seal.persistence.models import BillRecord, InsuranceRequest, SourceWorkbook
from cargo_seal.persistence.repository import describe, get_request
from conftest import FORMS


def modify(data, sheet, cell, value):
    wb = load_workbook(BytesIO(data))
    wb[sheet][cell] = value
    buf = BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


def counts(runtime):
    with runtime.sessions() as session:
        return tuple(
            session.scalar(select(func.count()).select_from(t))
            for t in (InsuranceRequest, BillRecord, SourceWorkbook)
        )


@pytest.mark.parametrize("version", [14, 15, 16, 20, 22])
def test_all_layouts(runtime, version):
    data = (FORMS / f"declaration-v{version}.xlsx").read_bytes()
    decl = parse_workbook(data, runtime.settings, runtime.contracts)
    assert decl.form_version == str(version)
    assert set(decl.summary) == set(runtime.contracts.layouts[version])
    assert decl.summary["loadport_locality"] == "Ust-Luga"
    assert decl.total_weight_mt == Decimal("1500")
    assert decl.total_value_usd_100 == Decimal("1500000")
    assert decl.bills[0].volume_bbl is None
    assert (
        decl.summary.get("deal_number") is None
        if version == 16
        else decl.summary["deal_number"] == f"DEMO-{version}"
    )
    if version == 16:
        assert decl.summary["weight_kg"] == "1500000"
        assert "insured: not supplied" in decl.warnings
    result = runtime.intake.ingest(data, "test.xlsx")
    with runtime.sessions() as session:
        saved = get_request(session, result.id)
        assert saved.source.content == data
        assert describe(saved, detail=True)["total_value_usd_100"] == "1500000"
    assert counts(runtime) == (1, 2, 1)


def test_regenerate(runtime, tmp_path):
    forms = generate_forms(tmp_path / "forms", runtime.contracts)
    assert len(forms) == 5
    for path in forms:
        parse_workbook(path.read_bytes(), runtime.settings, runtime.contracts)


def test_exact_replay_and_changed_deal(runtime, workbook_bytes):
    first = runtime.intake.ingest(workbook_bytes, "first.xlsx")
    replay = runtime.intake.ingest(workbook_bytes, "renamed.xlsx")
    changed = modify(workbook_bytes, "bl_breakdown", "E2", 1000001)
    second = runtime.intake.ingest(changed, "revision.xlsx")
    assert replay.duplicate and replay.id == first.id
    assert second.id != first.id
    assert counts(runtime) == (2, 4, 2)


def test_concurrent_replay(runtime, workbook_bytes):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda _: runtime.intake.ingest(workbook_bytes, "test.xlsx"),
                range(4),
            )
        )
    assert len({r.id for r in results}) == 1
    assert sum(not r.duplicate for r in results) == 1
    assert counts(runtime) == (1, 2, 1)


@pytest.mark.parametrize(
    "sheet,cell,value",
    [
        ("declaration_form", "B13", "1234568"),  # invalid IMO (row 13)
        ("declaration_form", "A3", "insured"),  # swapped known label
        ("bl_breakdown", "E2", -1),
        ("bl_breakdown", "D2", "NaN"),
        ("bl_breakdown", "B2", "11/12/2026"),
        ("bl_breakdown", "A2", None),
        ("bl_breakdown", "G2", "EUR"),
        ("bl_breakdown", "D2", "=100+900"),
        ("bl_breakdown", "A1", "Other"),
        ("bl_breakdown", "G1", "BL Number"),
    ],
)
def test_invalid_workbooks_are_atomic(
    runtime, workbook_bytes, sheet, cell, value
):
    data = modify(workbook_bytes, sheet, cell, value)
    with pytest.raises(InvalidWorkbook):
        runtime.intake.ingest(data, "invalid.xlsx")
    assert counts(runtime) == (0, 0, 0)


def test_cached_formula(runtime, workbook_bytes):
    data = modify(workbook_bytes, "bl_breakdown", "D2", "=100+900")
    output = BytesIO()
    with (
        ZipFile(BytesIO(data)) as src,
        ZipFile(output, "w", ZIP_DEFLATED) as dst,
    ):
        for name in src.namelist():
            content = src.read(name)
            if name == "xl/worksheets/sheet2.xml":
                assert b"<f>100+900</f><v></v>" in content
                content = content.replace(
                    b"<f>100+900</f><v></v>", b"<f>100+900</f><v>1000</v>"
                )
            dst.writestr(name, content)
    result = parse_workbook(
        output.getvalue(), runtime.settings, runtime.contracts
    )
    assert result.bills[0].weight_mt == Decimal(1000)


def test_rollback_after_insert(runtime, workbook_bytes, monkeypatch):
    from cargo_seal.persistence import repository

    actual = repository.insert_request

    def fail(*args, **kwargs):
        actual(*args, **kwargs)
        raise RuntimeError("simulated failure after flush")

    monkeypatch.setattr(repository, "insert_request", fail)
    with pytest.raises(RuntimeError):
        runtime.intake.ingest(workbook_bytes, "test.xlsx")
    assert counts(runtime) == (0, 0, 0)


def test_bad_archive(runtime):
    with pytest.raises(InvalidWorkbook):
        runtime.intake.ingest(b"not excel", "bad.xlsx")


def test_limit(runtime):
    with pytest.raises(UploadTooLarge):
        runtime.intake.ingest(
            b"0" * (runtime.settings.max_upload_bytes + 1), "big.xlsx"
        )


def test_weight_mismatch_is_warning(runtime, workbook_bytes):
    data = modify(workbook_bytes, "bl_breakdown", "D2", 999)
    decl = parse_workbook(data, runtime.settings, runtime.contracts)
    assert any("weight differs" in warning for warning in decl.warnings)
    assert decl.total_weight_mt == Decimal(1499)
