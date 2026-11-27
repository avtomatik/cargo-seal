"""Weekly intake reports, not exposure or premium reports."""

import json
import logging
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal, localcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Event
from zoneinfo import ZoneInfo

from cargo_seal.persistence.repository import describe, requests_between
from cargo_seal.report_xlsx import write_xlsx

log = logging.getLogger(__name__)


def last_due_week(now: datetime, settings) -> date:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    local = now.astimezone(ZoneInfo(settings.timezone))
    monday = local.date() - timedelta(days=local.weekday())
    if local.weekday() == 0 and local.time() < time(
        settings.hour, settings.minute
    ):
        monday -= timedelta(days=7)
    return monday - timedelta(days=7)


def report_path(settings, week: date) -> Path:
    if week.weekday() != 0:
        raise ValueError("Report week must start on Monday")
    return settings.report_dir / f"intake-{week.isoformat()}.json"


def build_report(runtime, week: date) -> dict:
    report_path(runtime.settings, week)
    zone = ZoneInfo(runtime.settings.timezone)
    end = week + timedelta(days=7)
    with runtime.sessions() as session:
        requests = [
            describe(r, detail=True)
            for r in requests_between(
                session,
                datetime.combine(week, time.min, zone),
                datetime.combine(end, time.min, zone),
            )
        ]
    with localcontext() as ctx:
        ctx.prec = 50
        total_weight = sum(
            (Decimal(r["total_weight_mt"]) for r in requests), Decimal(0)
        )
        total_value = sum(
            (Decimal(r["total_value_usd_100"]) for r in requests), Decimal(0)
        )
    return {
        "report_schema": 1,
        "week_start": week.isoformat(),
        "week_end_exclusive": end.isoformat(),
        "timezone": runtime.settings.timezone,
        "basis": "Accepted unique workbook submissions by received_at; not bound coverage",
        "request_count": len(requests),
        "bill_count": sum(len(r["bills"]) for r in requests),
        "warning_count": sum(len(r["warnings"]) for r in requests),
        "total_weight_mt": format(total_weight, "f"),
        "total_value_usd_100": format(total_value, "f"),
        "forms": {
            v: sum(r["form_version"] == v for r in requests)
            for v in sorted({r["form_version"] for r in requests})
        },
        "requests": [
            {
                k: r[k]
                for k in (
                    "id",
                    "received_at",
                    "form_version",
                    "deal_number",
                    "vessel_imo",
                    "total_weight_mt",
                    "total_value_usd_100",
                    "warnings",
                )
            }
            for r in requests
        ],
    }


def write_report(runtime, week: date, *, replace: bool = False) -> Path:
    target = report_path(runtime.settings, week)
    if target.exists() and not replace:
        if not target.with_suffix(".xlsx").exists():
            write_xlsx(
                json.loads(target.read_text(encoding="utf-8")),
                target.with_suffix(".xlsx"),
            )
        return target
    report = build_report(runtime, week)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=".report-",
            delete=False,
        ) as stream:
            tmp = Path(stream.name)
            json.dump(
                report, stream, ensure_ascii=False, indent=2, sort_keys=True
            )
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(tmp, target)
        else:
            # Publish atomically without overwriting a concurrent scheduler's result.
            try:
                os.link(tmp, target)
            except FileExistsError:
                pass
        # JSON is authoritative, including if another scheduler won publication.
        published = json.loads(target.read_text(encoding="utf-8"))
        write_xlsx(published, target.with_suffix(".xlsx"), replace=replace)
        return target
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def run_due(runtime, now: datetime) -> Path:
    return write_report(runtime, last_due_week(now, runtime.settings))


def serve_scheduler(runtime, stop: Event | None = None):
    stop = stop or Event()
    zone = ZoneInfo(runtime.settings.timezone)
    while not stop.is_set():
        try:
            run_due(runtime, datetime.now(zone))
        except Exception:
            log.exception("Weekly report failed; retrying at next poll")
        stop.wait(runtime.settings.poll_seconds)
