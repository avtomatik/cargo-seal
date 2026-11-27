"""Generate synthetic, specification-derived workbooks for all configured layouts."""

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def generate_forms(directory: Path, contracts) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for version, fields in sorted(contracts.layouts.items()):
        sample = {
            "deal_number": f"DEMO-{version:02}",
            "insured": "Example Cargo Trading Ltd",
            "address": "10 Fictional Wharf",
            "counterparty": "Example Commodity Buyer Ltd",
            "beneficiary_address": "20 Fictional Quay",
            "loadport_locality": "Ust Luga",
            "loadport_country": "Russia",
            "disport_locality": "Rotterdam",
            "disport_country": "Netherlands",
            "vessel": "MV Synthetic Example",
            "imo": "9999993",
            "date_built": date(2014, 5, 12),
            "surveyor_loadport": "Example Surveyor A",
            "surveyor_disport": "Example Surveyor B",
            "subject_matter_insured": "Synthetic commodity",
            "provisional": "No",
            "weight_metric": 1500,
            "ccy": "USD",
            "basis_of_valuation": "110%",
            "sum_insured": 1650000,
            "contract_number": f"TEST-CONTRACT-{version}",
            "disport_eta": date(2026, 12, 15),
            "weight_kg": 1500000,
        }
        # 999999 has a check digit of 3. This is synthetic; no claim of assignment.
        workbook = Workbook()
        workbook.properties.creator = "Cargo Seal synthetic fixtures"
        workbook.properties.lastModifiedBy = "Example Operator"
        summary = workbook.active
        summary.title = "declaration_form"
        summary.append([f"SYNTHETIC TEST DECLARATION — {version} fields"])
        summary.append(["Field", "Current"])
        for key in fields:
            summary.append([key, sample.get(key)])
        summary.column_dimensions["A"].width = 36
        summary.column_dimensions["B"].width = 42
        summary.freeze_panes = "B3"
        details = workbook.create_sheet("bl_breakdown")
        details.append(
            [
                "BL Number",
                "BL Date",
                "Subject Matter Insured",
                "Weight MT in Vacuum",
                "Sum Insured 100 USD",
                "Volume BBL",
                "CCY",
            ]
        )
        details.append(
            [
                "0001-A",
                date(2026, 11, 23),
                "Synthetic commodity",
                1000,
                1000000,
                None,
                "USD",
            ]
        )
        details.append(
            [
                "0002-B",
                date(2026, 11, 24),
                "Synthetic commodity",
                500,
                500000,
                3250,
                "USD",
            ]
        )
        details.freeze_panes = "C2"
        for i, width in enumerate((19, 16, 30, 24, 24, 18, 12), 1):
            details.column_dimensions[get_column_letter(i)].width = width
        for sheet, row in ((summary, 2), (details, 1)):
            for cell in sheet[row]:
                cell.fill = PatternFill("solid", fgColor="17365D")
                cell.font = Font(color="FFFFFF", bold=True)
                cell.alignment = Alignment(wrap_text=True)
            sheet.row_dimensions[row].height = 30
        for row in details.iter_rows(min_row=2, min_col=4, max_col=6):
            for cell in row:
                cell.number_format = "#,##0.000"
        path = directory / f"declaration-v{version}.xlsx"
        workbook.save(path)
        workbook.close()
        paths.append(path)
    return paths
