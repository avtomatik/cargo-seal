import json
from dataclasses import replace
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from cargo_seal.api import create_app
from cargo_seal.persistence.database import upgrade
from cargo_seal.reporting import last_due_week, run_due, write_report
from conftest import FORMS


def test_api(runtime, workbook_bytes):
    with TestClient(create_app(runtime.settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.post("/api/requests").status_code == 422
        assert (
            client.post(
                "/api/requests", files={"file": ("x.xlsx", b"bad")}
            ).status_code
            == 422
        )
        response = client.post(
            "/api/requests", files={"file": ("x.xlsx", workbook_bytes)}
        )
        assert response.status_code == 201
        request_id = response.json()["id"]
        assert (
            client.post(
                "/api/shipments/push",
                files={"file": ("again.xlsx", workbook_bytes)},
            ).status_code
            == 200
        )
        assert (
            client.get(f"/api/requests/{request_id}/source").content
            == workbook_bytes
        )
        assert (
            client.get(f"/api/requests/{request_id}").json()["total_weight_mt"]
            == "1500"
        )
        assert client.get("/api/requests/999999").status_code == 404
        assert (
            client.get("/api/requests?deal_number=DEMO-22").json()["items"][0][
                "id"
            ]
            == request_id
        )
        client.post(
            "/api/requests",
            files={
                "file": (
                    "v14.xlsx",
                    (FORMS / "declaration-v14.xlsx").read_bytes(),
                )
            },
        )
        first = client.get("/api/requests?limit=1").json()
        assert first["next_after_id"] == request_id
        assert (
            len(
                client.get(
                    f"/api/requests?after_id={request_id}&limit=1"
                ).json()["items"]
            )
            == 1
        )


@pytest.mark.parametrize(
    "now,expected",
    [
        (
            datetime(2026, 11, 23, 7, 59, tzinfo=timezone.utc),
            date(2026, 11, 9),
        ),
        (datetime(2026, 11, 23, 8, tzinfo=timezone.utc), date(2026, 11, 16)),
        (datetime(2026, 11, 26, 8, tzinfo=timezone.utc), date(2026, 11, 16)),
    ],
)
def test_schedule(runtime, now, expected):
    assert last_due_week(now, runtime.settings) == expected


def test_report_boundaries_replay_and_repair(runtime):
    week = date(2026, 11, 16)
    for version, instant in (
        (14, datetime(2026, 11, 15, 23, 59, tzinfo=timezone.utc)),
        (15, datetime(2026, 11, 16, tzinfo=timezone.utc)),
        (16, datetime(2026, 11, 22, 23, 59, tzinfo=timezone.utc)),
        (20, datetime(2026, 11, 23, tzinfo=timezone.utc)),
    ):
        runtime.intake.ingest(
            (FORMS / f"declaration-v{version}.xlsx").read_bytes(),
            "test.xlsx",
            now=instant,
        )
    path = run_due(runtime, datetime(2026, 11, 23, 8, tzinfo=timezone.utc))
    data = json.loads(path.read_text())
    assert data["request_count"] == 2
    assert data["bill_count"] == 4
    assert data["total_value_usd_100"] == "3000000"
    assert data["forms"] == {"15": 1, "16": 1}
    workbook = load_workbook(path.with_suffix(".xlsx"))
    assert workbook["Requests"].max_row == 3
    workbook.close()
    before = path.stat().st_mtime_ns
    path.with_suffix(".xlsx").unlink()
    assert write_report(runtime, week) == path
    assert path.stat().st_mtime_ns == before
    assert path.with_suffix(".xlsx").exists()


def test_empty_report(runtime):
    result = json.loads(write_report(runtime, date(2026, 11, 16)).read_text())
    assert result["request_count"] == 0
    assert result["total_value_usd_100"] == "0"


def test_migrations_idempotent(runtime):
    upgrade(runtime.engine)
    runtime.check()


def test_timezone(runtime):
    settings = replace(runtime.settings, timezone="Europe/London")
    assert last_due_week(
        datetime(2026, 7, 6, 7, tzinfo=timezone.utc), settings
    ) == date(2026, 6, 29)
