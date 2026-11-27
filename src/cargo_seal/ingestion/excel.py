"""Bounded, read-only XLSX adapter. No pandas, temporary files or formula evaluation."""

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from io import BytesIO
from itertools import zip_longest
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from cargo_seal.domain import BillOfLading, Declaration
from cargo_seal.ingestion.contracts import FormContracts
from cargo_seal.settings import Settings


class InvalidWorkbook(ValueError):
    pass


class UploadTooLarge(InvalidWorkbook):
    pass


def latin(value: str) -> str:
    if not re.search(r"[\u0400-\u052f]", value):
        return value
    # Keep the external package the only transliteration authority. No silent fallback.
    from textloom import transliterate

    return transliterate(value)


def header(value: object) -> str:
    normalized = latin(str(value or "").strip().casefold())
    return re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")


def text(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    result = str(value).strip()
    return result or None


def required(value: object, location: str) -> str:
    result = text(value)
    if result is None:
        raise InvalidWorkbook(f"{location}: required value missing")
    if len(result) > 4096:
        raise InvalidWorkbook(f"{location}: text too long")
    return result


def decimal(value: object, location: str) -> Decimal:
    try:
        if isinstance(value, bool):
            raise InvalidOperation
        result = Decimal(str(value))
        if (
            not result.is_finite()
            or result < 0
            or result >= Decimal("1e20")
            or result.as_tuple().exponent < -12
        ):
            raise InvalidOperation
        return result
    except (InvalidOperation, ValueError):
        raise InvalidWorkbook(
            f"{location}: expected non-negative decimal (max 12 fractional digits)"
        ) from None


def parse_date(value: object, location: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%b, %d %Y", "%d %B, %Y", "%d %B %Y"):
        try:
            return datetime.strptime(str(value), fmt).date()
        except ValueError:
            pass
    raise InvalidWorkbook(f"{location}: invalid or ambiguous date")


def validate_imo(value: object) -> str:
    result = required(value, "declaration_form.imo")
    if not re.fullmatch(r"[1-9][0-9]{6}", result) or sum(
        int(x) * w for x, w in zip(result[:6], range(7, 1, -1))
    ) % 10 != int(result[-1]):
        raise InvalidWorkbook(
            "declaration_form.imo: invalid seven-digit IMO checksum"
        )
    return result


def check_archive(data: bytes, settings: Settings) -> None:
    if len(data) > settings.max_upload_bytes:
        raise UploadTooLarge("Workbook exceeds upload limit")
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            names = {i.filename for i in entries}
            if len(entries) > 2000 or len(names) != len(entries):
                raise InvalidWorkbook(
                    "Invalid or excessive workbook archive entries"
                )
            if (
                sum(i.file_size for i in entries)
                > settings.max_uncompressed_bytes
            ):
                raise UploadTooLarge("Workbook exceeds expanded-size limit")
            if "xl/workbook.xml" not in names or any(
                "vbaproject" in n.lower() for n in names
            ):
                raise InvalidWorkbook("Expected a non-macro XLSX workbook")
    except BadZipFile:
        raise InvalidWorkbook("Expected a valid XLSX workbook") from None


def bounded_rows(sheet, max_rows: int, max_columns: int, cached_sheet=None):
    # Ignore misleading dimensions, and stop based on actual XML rows/cells.
    if (sheet.max_row or 0) > max_rows or (
        sheet.max_column or 0
    ) > max_columns:
        raise InvalidWorkbook(
            f"{sheet.title}: worksheet dimensions exceed limits"
        )
    sheet.reset_dimensions()
    if cached_sheet is not None:
        cached_sheet.reset_dimensions()
        cached_rows = cached_sheet.iter_rows(values_only=False)
    else:
        cached_rows = iter(())
    for index, row in enumerate(sheet.iter_rows(values_only=False), 1):
        if index > max_rows or len(row) > max_columns:
            raise InvalidWorkbook(f"{sheet.title}: worksheet exceeds limits")
        cached = next(cached_rows, ())
        values = []
        for cell, cache in zip_longest(row, cached):
            if cell is None:
                raise InvalidWorkbook(
                    f"{sheet.title} row {index}: inconsistent cached worksheet"
                )
            kind = getattr(cell, "data_type", None)
            if kind == "e":
                raise InvalidWorkbook(
                    f"{sheet.title} row {index}: Excel error cell"
                )
            if kind == "f":
                if (
                    cache is None
                    or cache.value is None
                    or getattr(cache, "data_type", None) == "e"
                ):
                    raise InvalidWorkbook(
                        f"{sheet.title} row {index}: formula has no usable cached result; recalculate and save in Excel"
                    )
                values.append(cache.value)
            else:
                values.append(cell.value)
        yield index, values


def parse_summary(
    sheet, contracts: FormContracts, cached_sheet=None
) -> tuple[str, dict[str, str | None], list[str]]:
    rows = []
    for row_num, values in bounded_rows(sheet, 128, 16, cached_sheet):
        if row_num <= 2:  # legacy pandas skiprows=1 plus header row
            continue
        if not any(v is not None for v in values):
            continue
        if (
            len(values) < 1
            or text(values[0]) is None
            or any(v is not None for v in values[2:])
        ):
            raise InvalidWorkbook(
                f"declaration_form row {row_num}: expected label and value"
            )
        rows.append((values[0], values[1] if len(values) > 1 else None))
    fields = contracts.layouts.get(len(rows))
    if fields is None:
        raise InvalidWorkbook(
            f"Unsupported declaration layout: {len(rows)} fields"
        )
    # Legacy forms are positional; canonical labels permit stronger validation when recognizable.
    known = set().union(*map(set, contracts.layouts.values()))
    labels = [header(label) for label, _ in rows]
    if set(labels) & known and any(
        label in known and label != key for label, key in zip(labels, fields)
    ):
        raise InvalidWorkbook(
            "declaration_form: recognizable labels are out of contract order"
        )
    warnings = []
    if labels != list(fields):
        warnings.append(
            "Legacy labels detected; summary mapped by configured row positions"
        )
    summary = {}
    for key, (_, value) in zip(fields, rows, strict=True):
        normalized = text(value)
        if normalized and normalized.casefold() in contracts.placeholders:
            normalized = None
        if normalized and key in contracts.clean_fields:
            normalized = " ".join(normalized.split())
        if normalized and key in {"loadport_locality", "disport_locality"}:
            normalized = contracts.port_replacements.get(
                normalized.casefold(), normalized
            )
        if normalized and len(normalized) > 4096:
            raise InvalidWorkbook(f"declaration_form.{key}: text too long")
        summary[key] = normalized
    for key in ("vessel", "imo", "date_built", "ccy", "sum_insured"):
        required(summary.get(key), f"declaration_form.{key}")
    if summary.get("deal_number") and len(summary["deal_number"]) > 128:
        raise InvalidWorkbook("deal_number: maximum 128 characters")
    summary["imo"] = validate_imo(summary["imo"])
    summary["date_built"] = parse_date(
        rows[fields.index("date_built")][1], "date_built"
    ).isoformat()
    summary["ccy"] = required(summary["ccy"], "ccy").upper()
    if not re.fullmatch(r"[A-Z]{3}", summary["ccy"]):
        raise InvalidWorkbook("ccy: expected a three-letter currency code")
    for key in ("sum_insured", "weight_metric", "weight_kg"):
        if summary.get(key) is not None:
            summary[key] = format(decimal(summary[key], key), "f")
    if summary.get("disport_eta") is not None:
        summary["disport_eta"] = parse_date(
            rows[fields.index("disport_eta")][1], "disport_eta"
        ).isoformat()
    for key in (
        "deal_number",
        "insured",
        "loadport_locality",
        "loadport_country",
        "disport_locality",
        "disport_country",
    ):
        if not summary.get(key):
            warnings.append(f"{key}: not supplied")
    # Additional Latin projections are explicitly marked, never overwrite observations.
    for key in (
        "vessel",
        "insured",
        "counterparty",
        "address",
        "beneficiary_address",
        "loadport_locality",
        "loadport_country",
        "disport_locality",
        "disport_country",
    ):
        value = summary.get(key)
        if value and (transliterated := latin(value)) != value:
            summary[f"{key}_latin"] = transliterated
    return str(len(rows)), summary, warnings


def parse_bills(
    sheet, settings: Settings, cached_sheet=None
) -> tuple[BillOfLading, ...]:
    rows = iter(
        bounded_rows(sheet, settings.max_bill_rows + 1, 128, cached_sheet)
    )
    _, values = next(rows, (0, []))
    columns = {header(v): i for i, v in enumerate(values) if text(v)}
    if len(columns) != sum(bool(text(v)) for v in values):
        raise InvalidWorkbook(
            "bl_breakdown: duplicate normalized column names"
        )
    expected = {
        "bl_number",
        "bl_date",
        "subject_matter_insured",
        "weight_mt_in_vacuum",
        "sum_insured_100_usd",
    }
    if missing := expected - columns.keys():
        raise InvalidWorkbook(
            f"bl_breakdown: missing columns: {', '.join(sorted(missing))}"
        )
    bills = []
    for row_num, row in rows:
        if not any(v is not None for v in row):
            continue

        def value(key):
            idx = columns.get(key, len(row))
            return row[idx] if idx < len(row) else None

        def loc(key):
            return f"bl_breakdown row {row_num}.{key}"

        ccy = text(value("ccy"))
        if ccy and ccy.upper() != "USD":
            raise InvalidWorkbook(
                f"{loc('ccy')}: conflicts with explicitly USD-valued column"
            )
        bills.append(
            BillOfLading(
                row_num,
                required(value("bl_number"), loc("bl_number")),
                parse_date(value("bl_date"), loc("bl_date")),
                required(
                    value("subject_matter_insured"),
                    loc("subject_matter_insured"),
                ),
                decimal(
                    value("weight_mt_in_vacuum"), loc("weight_mt_in_vacuum")
                ),
                decimal(
                    value("sum_insured_100_usd"), loc("sum_insured_100_usd")
                ),
                (
                    decimal(value("volume_bbl"), loc("volume_bbl"))
                    if value("volume_bbl") is not None
                    else None
                ),
            )
        )
    if not bills:
        raise InvalidWorkbook("bl_breakdown: at least one bill required")
    return tuple(bills)


def parse_workbook(
    data: bytes, settings: Settings, contracts: FormContracts
) -> Declaration:
    check_archive(data, settings)
    try:
        workbook = load_workbook(
            BytesIO(data), read_only=True, data_only=False, keep_links=False
        )
        cached = None
        try:
            cached = load_workbook(
                BytesIO(data), read_only=True, data_only=True, keep_links=False
            )
            if missing := {"declaration_form", "bl_breakdown"} - set(
                workbook.sheetnames
            ):
                raise InvalidWorkbook(
                    f"Missing worksheets: {', '.join(sorted(missing))}"
                )
            version, summary, warnings = parse_summary(
                workbook["declaration_form"],
                contracts,
                cached["declaration_form"],
            )
            bills = parse_bills(
                workbook["bl_breakdown"], settings, cached["bl_breakdown"]
            )
            # Only compare weights when explicitly supplied in a known unit.
            with localcontext() as ctx:
                ctx.prec = 50
                weight = sum((b.weight_mt for b in bills), Decimal(0))
                declared = summary.get("weight_metric") or summary.get(
                    "weight_kg"
                )
                if declared is not None:
                    declared_weight = Decimal(declared)
                    if summary.get("weight_metric") is None:
                        declared_weight /= Decimal(1000)
                    if declared_weight != weight:
                        warnings.append(
                            "Declared cargo weight differs from BL total; review source values"
                        )
            operator = text(workbook.properties.lastModifiedBy)
            if not operator:
                warnings.append(
                    "Workbook lastModifiedBy is missing; operator unknown"
                )
            return Declaration(
                version, operator, summary, bills, tuple(warnings)
            )
        finally:
            workbook.close()
            if cached is not None:
                cached.close()
    except InvalidWorkbook:
        raise
    except (
        BadZipFile,
        InvalidFileException,
        DefusedXmlException,
        ParseError,
        KeyError,
        ValueError,
        TypeError,
        OSError,
        IndexError,
    ) as exc:
        raise InvalidWorkbook(
            "Malformed or unsupported XLSX workbook"
        ) from exc
