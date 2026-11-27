import argparse
import json
import logging
import sys
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from cargo_seal.drafts import generate_draft
from cargo_seal.fixtures import generate_forms
from cargo_seal.ingestion.contracts import load_contracts
from cargo_seal.ingestion.excel import InvalidWorkbook, parse_workbook
from cargo_seal.persistence.database import upgrade
from cargo_seal.reporting import last_due_week, serve_scheduler, write_report
from cargo_seal.runtime import Runtime
from cargo_seal.settings import get_settings, load_settings
from cargo_seal.workflow import Category, create_shipment, evidence, register_document


def parser():
    root = argparse.ArgumentParser(prog="cargo-seal")
    root.add_argument(
        "--config", type=Path, help="Override settings TOML path"
    )
    sub = root.add_subparsers(dest="command", required=True)
    db = sub.add_parser("db")
    db.add_argument("action", choices=["upgrade", "check"])
    for command in ("validate", "ingest"):
        p = sub.add_parser(command)
        p.add_argument("files", type=Path, nargs="+")
    fixtures = sub.add_parser("fixtures")
    fixtures.add_argument(
        "--output", type=Path, default=Path("fixtures/forms")
    )
    report = sub.add_parser("report")
    report.add_argument(
        "--week", type=date.fromisoformat, help="Monday YYYY-MM-DD"
    )
    report.add_argument("--replace", action="store_true")
    sub.add_parser("scheduler")
    shipment = sub.add_parser("shipment")
    shipment.add_argument("request_id", type=int)
    shipment.add_argument("--chain-id")
    draft = sub.add_parser("draft")
    draft.add_argument("request_id", type=int)
    draft.add_argument("template", type=Path)
    draft.add_argument("output", type=Path)
    draft.add_argument("--overrides", type=Path)
    draft.add_argument("--repeat-bills", action="store_true")
    vessel = sub.add_parser("vessel")
    vessel.add_argument("imo")
    vessel.add_argument("--as-of", type=date.fromisoformat)
    ev = sub.add_parser("add-evidence")
    ev.add_argument("imo")
    ev.add_argument("category", choices=[c.value for c in Category])
    ev.add_argument("file", type=Path)
    ev.add_argument("--provider")
    ev.add_argument("--number")
    ev.add_argument("--issued-on", type=date.fromisoformat)
    ev.add_argument("--expires-on", type=date.fromisoformat)
    api = sub.add_parser("serve")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    return root


def read_bounded(path, limit):
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def main(argv=None):
    args = parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    runtime = None
    try:
        settings = (
            load_settings(args.config) if args.config else get_settings()
        )
        if args.command == "fixtures":
            for path in generate_forms(
                args.output, load_contracts(settings.forms_file)
            ):
                print(path)
            return 0
        if args.command == "validate":
            contracts = load_contracts(settings.forms_file)
            failed = False
            for path in args.files:
                try:
                    decl = parse_workbook(
                        read_bounded(path, settings.max_upload_bytes),
                        settings,
                        contracts,
                    )
                    print(
                        json.dumps(
                            {
                                "file": str(path),
                                "form_version": decl.form_version,
                                "bill_count": len(decl.bills),
                                "warnings": decl.warnings,
                            },
                            ensure_ascii=False,
                        )
                    )
                except (InvalidWorkbook, OSError) as exc:
                    print(f"{path}: {exc}", file=sys.stderr)
                    failed = True
            return int(failed)
        if args.command == "serve":
            import uvicorn

            from cargo_seal.api import create_app

            uvicorn.run(create_app(settings), host=args.host, port=args.port)
            return 0
        runtime = Runtime(settings)
        if args.command == "db" and args.action == "upgrade":
            upgrade(runtime.engine)
            print("Database upgraded")
            return 0
        runtime.check()
        if args.command == "db":
            print("Database schema current")
        elif args.command == "ingest":
            failed = False
            for path in args.files:
                try:
                    result = runtime.intake.ingest(
                        read_bounded(path, settings.max_upload_bytes),
                        path.name,
                    )
                    print(json.dumps(asdict(result), ensure_ascii=False))
                except (InvalidWorkbook, OSError) as exc:
                    print(f"{path}: {exc}", file=sys.stderr)
                    failed = True
            return int(failed)
        elif args.command == "report":
            now = datetime.now(timezone.utc)
            week = args.week or last_due_week(now, settings)
            if (
                week + timedelta(days=7)
                > now.astimezone(ZoneInfo(settings.timezone)).date()
            ):
                raise ValueError("Report week has not finished")
            print(write_report(runtime, week, replace=args.replace))
        elif args.command == "shipment":
            print(
                json.dumps(
                    create_shipment(
                        runtime.sessions, args.request_id, args.chain_id
                    )
                )
            )
        elif args.command == "vessel":
            with runtime.sessions() as session:
                print(
                    json.dumps(
                        evidence(
                            session,
                            args.imo,
                            args.as_of or datetime.now(timezone.utc).date(),
                            settings.agreed_class_providers,
                        ),
                        default=str,
                        ensure_ascii=False,
                    )
                )
        elif args.command == "add-evidence":
            result = register_document(
                runtime.sessions,
                args.imo,
                args.category,
                read_bounded(args.file, settings.max_upload_bytes),
                args.file.name,
                provider=args.provider,
                number=args.number,
                issued_on=args.issued_on,
                expires_on=args.expires_on,
                max_bytes=settings.max_upload_bytes,
            )
            print(json.dumps(result, default=str, ensure_ascii=False))
        elif args.command == "draft":
            if args.output.exists():
                raise ValueError("Output already exists")
            overrides = (
                json.loads(args.overrides.read_text(encoding="utf-8"))
                if args.overrides
                else None
            )
            template = read_bounded(args.template, settings.max_upload_bytes)
            if len(template) > settings.max_upload_bytes:
                raise ValueError("Template exceeds upload limit")
            draft_id, output = generate_draft(
                runtime.sessions,
                args.request_id,
                template,
                overrides,
                repeat_bills=args.repeat_bills,
            )
            with args.output.open("xb") as stream:
                stream.write(output)
            print(json.dumps({"id": draft_id, "output": str(args.output)}))
        elif args.command == "scheduler":
            serve_scheduler(runtime)
        return 0
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"cargo-seal: {exc}", file=sys.stderr)
        return 1
    finally:
        if runtime is not None:
            runtime.close()
