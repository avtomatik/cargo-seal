"""Human-readable workbook generated from the published JSON report."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


def safe_row(sheet, values):
    sheet.append(values)
    # Explicit string cell type: uploaded deal numbers etc. must never become formulas.
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def write_xlsx(report: dict, target: Path, *, replace: bool = False) -> Path:
    if target.exists() and not replace:
        return target
    book = Workbook()
    summary = book.active
    summary.title = "Weekly intake"
    safe_row(summary, ["Metric", "Value"])
    for key in (
        "week_start",
        "week_end_exclusive",
        "timezone",
        "request_count",
        "bill_count",
        "warning_count",
        "total_weight_mt",
        "total_value_usd_100",
        "basis",
    ):
        safe_row(summary, [key, report[key]])
    for version, count in report["forms"].items():
        safe_row(summary, [f"Form v{version}", count])
    details = book.create_sheet("Requests")
    keys = (
        "id",
        "received_at",
        "form_version",
        "deal_number",
        "vessel_imo",
        "total_weight_mt",
        "total_value_usd_100",
        "warnings",
    )
    safe_row(details, list(keys))
    for request in report["requests"]:
        safe_row(
            details,
            [
                request[key] if key != "warnings" else "; ".join(request[key])
                for key in keys
            ],
        )
    for sheet, widths in (
        (summary, (30, 75)),
        (details, (12, 36, 18, 25, 18, 24, 26, 65)),
    ):
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="17365D")
            cell.font = Font(color="FFFFFF", bold=True)
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
    # Decimal strings are deliberate: no Excel binary64 rounding of authoritative values.
    tmp = None
    try:
        with NamedTemporaryFile(
            dir=target.parent, prefix=".report-", suffix=".xlsx", delete=False
        ) as stream:
            tmp = Path(stream.name)
        book.save(tmp)
        with tmp.open("rb") as stream:
            os.fsync(stream.fileno())
        if replace:
            os.replace(tmp, target)
        else:
            try:
                os.link(tmp, target)
            except FileExistsError:
                pass
        return target
    finally:
        book.close()
        if tmp is not None:
            tmp.unlink(missing_ok=True)
