from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from mergefolio import MergeError, fields
from sqlalchemy import func, select

from cargo_seal.api import create_app
from cargo_seal.drafts import DRAFT_STATUS, generate_draft
from cargo_seal.persistence.models import (
    DocumentDraft,
    Shipment,
    ShipmentChain,
    Vessel,
    VesselDocument,
)
from cargo_seal.workflow import Category, Conflict, create_shipment, evidence, register_document
from conftest import FORMS

TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "fixtures/templates/request-draft.docx"
)
PDF = b"%PDF-1.7\n% Synthetic bytes for signature-check test only\n%%EOF"


def test_shipments(runtime, workbook_bytes):
    first = runtime.intake.ingest(workbook_bytes, "a.xlsx")
    second = runtime.intake.ingest(
        (FORMS / "declaration-v14.xlsx").read_bytes(), "b.xlsx"
    )
    with runtime.sessions() as s:
        assert s.scalar(select(func.count()).select_from(Shipment)) == 0
        assert s.scalar(select(func.count()).select_from(Vessel)) == 1
    a = create_shipment(runtime.sessions, first.id)
    b = create_shipment(runtime.sessions, second.id, a["chain_id"])
    assert a["id"] != b["id"]
    assert a["chain_id"] == b["chain_id"]
    assert a["status"] == "DRAFT"
    assert create_shipment(runtime.sessions, first.id) == a
    with pytest.raises(Conflict):
        create_shipment(runtime.sessions, first.id, "another")
    with runtime.sessions() as s:
        assert s.scalar(select(func.count()).select_from(ShipmentChain)) == 1


def test_concurrent_shipment(runtime, workbook_bytes):
    request = runtime.intake.ingest(workbook_bytes, "a.xlsx")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(
                lambda _: create_shipment(runtime.sessions, request.id),
                range(4),
            )
        )
    assert len({r["id"] for r in results}) == 1
    with runtime.sessions() as s:
        assert s.scalar(select(func.count()).select_from(ShipmentChain)) == 1


def test_vessel_evidence(runtime, workbook_bytes):
    runtime.intake.ingest(workbook_bytes, "a.xlsx")
    with runtime.sessions() as s:
        imo = s.scalar(select(Vessel.imo))
        assert set(
            evidence(s, imo, date(2026, 1, 1))["missing_required_categories"]
        ) == {"pi_policy", "class_certificate"}
    a = register_document(
        runtime.sessions,
        imo,
        Category.PI,
        PDF,
        "pi.pdf",
        expires_on=date(2026, 12, 31),
    )
    replay = register_document(
        runtime.sessions,
        imo,
        Category.PI,
        PDF,
        "again.pdf",
        expires_on=date(2026, 12, 31),
    )
    assert a["id"] == replay["id"]
    with pytest.raises(Conflict):
        register_document(
            runtime.sessions,
            imo,
            Category.PI,
            PDF,
            "pi.pdf",
            expires_on=date(2027, 1, 1),
        )
    register_document(
        runtime.sessions,
        imo,
        Category.CLASS,
        PDF + b"\nclass",
        "class.pdf",
        issued_on=date(2025, 1, 1),
        expires_on=date(2026, 1, 1),
    )
    register_document(
        runtime.sessions, imo, Category.HM, PDF + b"\nhm", "hm.pdf"
    )
    with runtime.sessions() as s:
        view = evidence(s, imo, date(2026, 1, 2))
        assert view["missing_required_categories"] == []
        assert view["required_categories_without_in_date_evidence"] == [
            "class_certificate"
        ]
        assert [d["date_status"] for d in view["documents"]] == [
            "within_dates",
            "expired",
            "expiry_unknown",
        ]
        assert s.get(VesselDocument, a["id"]).content == PDF


def test_draft(runtime, workbook_bytes):
    request = runtime.intake.ingest(workbook_bytes, "a.xlsx")
    template = TEMPLATE.read_bytes()
    draft_id, data = generate_draft(
        runtime.sessions, request.id, template, repeat_bills=True
    )
    assert fields(data) == frozenset()
    with ZipFile(BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode()
        assert DRAFT_STATUS in xml
        assert xml.count("<w:tr>") == 3
    with runtime.sessions() as s:
        row = s.get(DocumentDraft, draft_id)
        assert row.content == data and row.template == template
        assert s.scalar(select(func.count()).select_from(Shipment)) == 0
    with pytest.raises(ValueError):
        generate_draft(
            runtime.sessions,
            request.id,
            template,
            {"draft_status": "issued"},
            repeat_bills=True,
        )
    with pytest.raises(MergeError):
        generate_draft(runtime.sessions, request.id, template)
    with runtime.sessions() as s:
        assert s.scalar(select(func.count()).select_from(DocumentDraft)) == 1


def test_new_api(runtime, workbook_bytes):
    request = runtime.intake.ingest(workbook_bytes, "a.xlsx")
    with TestClient(create_app(runtime.settings)) as client:
        imo = client.get(f"/api/requests/{request.id}").json()["vessel_imo"]
        assert client.get(f"/api/vessels/{imo}").status_code == 200
        assert (
            client.put(
                f"/api/vessels/{imo}",
                json={"vessel_type": "tanker", "deadweight": "1234.50"},
            ).json()["deadweight"]
            == "1234.50"
        )
        response = client.post(
            f"/api/vessels/{imo}/documents",
            data={"category": "pi_policy", "expires_on": "2028-12-31"},
            files={"file": ("pi.pdf", PDF)},
        )
        assert response.status_code == 200, response.text
        assert (
            client.get(
                f"/api/vessels/{imo}/documents/{response.json()['id']}/source"
            ).content
            == PDF
        )
        result = client.post(
            f"/api/requests/{request.id}/shipment", json={}
        ).json()
        assert (
            client.get(f"/api/chains/{result['chain_id']}").status_code == 200
        )
        assert client.get(f"/api/shipments/{result['id']}").json() == result
        assert client.get(f"/api/shipments/{request.id}").status_code == 200
        response = client.post(
            f"/api/requests/{request.id}/drafts",
            data={"repeat_bills": "true"},
            files={"template": ("template.docx", TEMPLATE.read_bytes())},
        )
        assert response.status_code == 201, response.text
        assert not fields(client.get(response.json()["download"]).content)
        assert (
            len(
                client.get(f"/api/requests/{request.id}/drafts").json()[
                    "items"
                ]
            )
            == 1
        )


def test_textloom_actual(runtime, workbook_bytes):
    tl = pytest.importorskip(
        "textloom", reason="Offline environment lacks external package"
    )
    from test_ingestion import modify

    from cargo_seal.ingestion.excel import header, parse_workbook

    data = modify(workbook_bytes, "declaration_form", "B12", "Привет Мир")
    declaration = parse_workbook(data, runtime.settings, runtime.contracts)
    assert declaration.summary["vessel"] == "Привет Мир"
    assert declaration.summary["vessel_latin"] == tl.transliterate(
        "Привет Мир"
    )
    assert header("Цена товара") == "tsena_tovara"


def test_upgrade_existing_db(tmp_path, workbook_bytes):
    from datetime import datetime, timezone
    from hashlib import sha256

    from alembic import command

    from cargo_seal.ingestion.excel import parse_workbook
    from cargo_seal.persistence.database import migration_config, upgrade
    from cargo_seal.persistence.repository import insert_request
    from cargo_seal.runtime import Runtime
    from cargo_seal.settings import Settings

    runtime = Runtime(
        Settings(f"sqlite:///{tmp_path / 'old.sqlite3'}", tmp_path / "reports")
    )
    try:
        config = migration_config()
        with runtime.engine.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "0001_intake")
        declaration = parse_workbook(
            workbook_bytes, runtime.settings, runtime.contracts
        )
        with runtime.sessions.begin() as s:
            insert_request(
                s,
                declaration,
                sha256(workbook_bytes).hexdigest(),
                "old.xlsx",
                workbook_bytes,
                datetime.now(timezone.utc),
            )
        upgrade(runtime.engine)
        with runtime.sessions() as s:
            assert (
                s.get(Vessel, declaration.summary["imo"]).name
                == declaration.summary["vessel"]
            )
            assert s.scalar(select(func.count()).select_from(Shipment)) == 0
    finally:
        runtime.close()


def test_transliteration_adapter(runtime, workbook_bytes, monkeypatch):
    import sys
    from types import SimpleNamespace

    from test_ingestion import modify

    from cargo_seal.ingestion.excel import header, parse_workbook

    seen = []

    def stub(value):
        seen.append(value)
        return {"Привет Мир": "Privet Mir", "цена товара": "tsena tovara"}.get(
            value, value
        )

    monkeypatch.setitem(
        sys.modules, "textloom", SimpleNamespace(transliterate=stub)
    )
    declaration = parse_workbook(
        modify(workbook_bytes, "declaration_form", "B12", "Привет Мир"),
        runtime.settings,
        runtime.contracts,
    )
    assert declaration.summary["vessel"] == "Привет Мир"
    assert declaration.summary["vessel_latin"] == "Privet Mir"
    assert header("Цена товара") == "tsena_tovara"
    assert seen == ["Привет Мир", "цена товара"]


def test_configured_class_provider(runtime, workbook_bytes):
    runtime.intake.ingest(workbook_bytes, "a.xlsx")
    with runtime.sessions() as s:
        imo = s.scalar(select(Vessel.imo))
    register_document(
        runtime.sessions,
        imo,
        Category.CLASS,
        PDF,
        "class.pdf",
        provider=" Example  Class ",
    )
    with runtime.sessions() as s:
        assert (
            evidence(s, imo, date(2026, 1, 2))["documents"][0][
                "provider_on_configured_class_list"
            ]
            is None
        )
        assert (
            evidence(s, imo, date(2026, 1, 2), ["Example Class"])["documents"][
                0
            ]["provider_on_configured_class_list"]
            is True
        )
        assert (
            evidence(s, imo, date(2026, 1, 2), ["Another Class"])["documents"][
                0
            ]["provider_on_configured_class_list"]
            is False
        )
