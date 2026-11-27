# XLSX contract

Source: the original archive's `config/excel_config.toml`, corroborated by `config/columns.yaml`, and the original `ExcelReader`, `SummaryFromExcelProcessor` and declaration service. All five layouts are supported; numbers denote field count, not an independently established business version.

| Layout | Distinctive fields / omissions |
|---|---|
| 14 | Minimal declaration; no surveyors, cargo weight or valuation basis |
| 15 | Adds loading-port surveyor to 14 |
| 16 | No deal number or insured/address; adds both surveyors, cargo, provisional flag and weight in kg |
| 20 | Default full layout with metric weight and valuation basis |
| 22 | Adds contract number and discharge ETA to 20 |

The exact ordered fields are in `src/cargo_seal/resources/forms.toml`. `declaration_form` has a title row, a header row, then one field per row (label in A, value in B). Blank value cells retain their position, while fully empty rows are ignored. Unknown layouts are rejected instead of silently falling back to 20. Canonical labels and familiar normalized labels are checked for order; other labels can be positionally mapped with a warning. Because real legacy labels were not supplied, row order remains the fallback, and unfamiliar labels may not detect a rearrangement. Add aliases once real forms are available. Case and punctuation of entity names are preserved rather than destructively title-casing or fuzzy-merging parties. Configured placeholder tokens become null; port spelling substitutions apply only to port localities. The original legacy cleanup of “for orders” and “to the order of” is intentionally not applied automatically; these qualifiers can be legally meaningful. Raw file remains available.

`bl_breakdown` uses a header in row 1 with required normalized names:

- `bl_number` (text; keep leading zeros by entering as text in Excel)
- `bl_date` (Excel date, ISO date or supported unambiguous English dates)
- `subject_matter_insured`
- `weight_mt_in_vacuum` (nonnegative decimal)
- `sum_insured_100_usd` (nonnegative decimal, USD by column definition)

Optional: `volume_bbl`, `ccy` (if present must be USD for that explicitly USD column). Completely blank rows are ignored; partial rows are validated, not discarded. A BL number may occur multiple times for different lines; source row is the line identity. Summary `sum_insured` is not assumed equal to the USD 100% bill total. Summary valuation basis retained as source text; no implied margin or risk rating. Summary kg remains kg; no unit substitution. A mismatch between an explicitly declared metric/kg weight and BL weight is recorded as a warning, not silently resolved. Deal identifiers are limited to 128 characters. Summary vessel, IMO checksum, built date, currency code and insured sum must be present; missing deal, insured or ports are warnings, not invented facts. Currency code validation checks syntax, not ISO membership. Missing operator metadata is a warning.

Cached formulas are read as saved values (not evaluated and not guaranteed current); absent/error caches are rejected. Recalculate and save the workbook in Excel before submission. No macros or external links are executed; workbook archive size, sheet dimensions and bill rows are limited. The original exact XLSX bytes remain authoritative for fields not modeled, formulas, styles, and labels.

## Synthetic fixtures

`fixtures/forms/declaration-v{14,15,16,20,22}.xlsx` have both expected sheets and synthetic metadata, two BL rows, 1,500 MT total, USD 1,500,000 at 100%, and a fictional example vessel with a checksum-valid IMO string (not a claim about actual registration). The declared sum is 1,650,000; layouts 20/22 contain a 110% basis. Recreate using `cargo-seal fixtures`. These are specification-valid, not replicas of original customer forms. Workbook ZIP metadata may differ on regeneration; byte-level deduplication intentionally only recognizes identical bytes.
