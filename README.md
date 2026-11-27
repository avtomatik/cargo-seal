# Cargo Seal

**Marine cargo insurance intake, vessel evidence and draft workflow** · v0.3.0

Cargo Seal accepts versioned XLSX declarations, validates them, preserves the exact submitted workbook and normalized observations in SQLite, and produces weekly operational reports. It also manages vessel evidence, explicit shipment chains and non-binding Word drafts. It is not an underwriting or policy issuance engine.

## Quick start

Python 3.13+ (CI targets 3.13 and 3.14), [uv](https://docs.astral.sh/uv/).

```sh
uv sync --extra dev
uv run cargo-seal db upgrade
uv run cargo-seal validate fixtures/forms/*.xlsx
uv run cargo-seal ingest fixtures/forms/*.xlsx
uv run cargo-seal serve
```

Open http://127.0.0.1:8000/docs. The five files are fictional test data. Do **not** ingest them into an operational database. For an isolated demonstration, use `./ops/scripts/showcase.sh` instead. Shell glob expansion examples assume Bash or similar; on Windows pass files individually or use the PowerShell example below.

```powershell
Get-ChildItem fixtures/forms/*.xlsx | ForEach-Object { uv run cargo-seal validate $_.FullName }
```

## Docker

```sh
docker compose up --build -d
docker compose logs -f api scheduler
```

The one-shot migration service runs before API and scheduler. Both use one named volume mounted at `/app/var`; the API binds to loopback on the host. Use `docker compose down` without `-v` to retain data. This deployment is local/trusted only (no authentication). See [workflow and deployment](docs/WORKFLOW.md).

## Interfaces

| Operation | CLI | API |
|---|---|---|
| Database migrations | `cargo-seal db upgrade` | — |
| Check schema | `cargo-seal db check` | `GET /health` |
| Validate without writes | `cargo-seal validate FILE.xlsx` | — |
| Ingest workbook(s) | `cargo-seal ingest FILE.xlsx ...` | `POST /api/requests` (multipart `file`) |
| List/filter | — | `GET /api/requests?limit=100&after_id=0&deal_number=...&imo=...` |
| Request details | — | `GET /api/requests/{id}` |
| Retrieve exact workbook | — | `GET /api/requests/{id}/source` |
| Generate dummy files | `cargo-seal fixtures --output fixtures/forms` | — |
| Report | `cargo-seal report --week YYYY-MM-DD` | — |
| Scheduled reports | `cargo-seal scheduler` | — |
| Assign request to shipment | `cargo-seal shipment ID [--chain-id UUID]` | `POST /api/requests/{id}/shipment` |
| Shipments and chains | — | `GET /api/shipments`, `GET /api/chains` |
| Vessel profile | `cargo-seal vessel IMO` | `PUT /api/vessels/{imo}`, `GET /api/vessels/{imo}` |
| Register vessel evidence | `cargo-seal add-evidence IMO CATEGORY FILE.pdf` | `POST /api/vessels/{imo}/documents` |
| Draft Word document | `cargo-seal draft ID TEMPLATE.docx OUTPUT.docx --repeat-bills` | `POST /api/requests/{id}/drafts` |
| List/download draft | — | `GET /api/requests/{id}/drafts`, `GET /api/drafts/{uuid}/source` |

```sh
curl -F 'file=@fixtures/forms/declaration-v22.xlsx' http://127.0.0.1:8000/api/requests
```

HTTP 201 for a new workbook, 200 for an exact replay, 422 for invalid form, 413 for a size violation. Legacy `/api/shipments/push` and `/api/shipments/{id}` aliases return the new JSON contract, not the old HTML or shipment schema. No alternate request creation endpoint is available. `validate` and `ingest` process multiple paths independently, returning a nonzero exit code if any fails.

## Weekly reporting

After migration, run a separate long-lived process (e.g. supervised by systemd or another service manager):

```sh
uv run cargo-seal scheduler
```

Default: Monday at 08:00 UTC, reporting the previous Monday 00:00 through next Monday 00:00 (exclusive). Configure timezone and time in `config/settings.toml`. The scheduler polls every minute; it generates the latest due week at startup, including empty reports, and skips already published reports. Earlier missed weeks can be generated manually using `--week`; unfinished weeks are rejected by the CLI. Only one scheduler is recommended; atomic file publication protects against duplicate routine runs. Schedule is not active until this process runs.

Outputs under `var/reports/`: `intake-YYYY-MM-DD.json` (authoritative) and `.xlsx` (human-readable). Counts include accepted unique **workbook submissions**, not distinct shipments or bound coverages. A changed workbook for the same deal is a separate submission. Totals are BL weight in metric tonnes and explicitly USD-valued 100% basis; no FX conversion or premium assumptions. Exact decimals are stored as text in XLSX to avoid binary64 rounding. `--replace` deliberately rebuilds both artifacts; run it with the scheduler stopped. A missing XLSX is repaired from the JSON at the next invocation.

## Configuration and storage

TOML only; see `config/README.md`. SQLite file `var/cargo-seal.sqlite3`, foreign keys enabled, WAL and busy timeout. SQLAlchemy 2.x and Alembic provide explicit migrations. Migrate before starting either service. The original workbook is stored in a separate BLOB table, in the same transaction as the request and its bills; back up the database with SQLite's online backup API (do not copy a live main file without its WAL). Protect database, backups and report files as confidential business data.

To use a different configuration: `uv run cargo-seal --config /path/settings.toml db upgrade` or export `CARGO_SEAL_CONFIG`. Scripts under `ops/scripts` resolve project paths relative to themselves and can be run from any working directory.

## Validation & tests

```sh
uv run --extra dev pytest
uv run --extra dev ruff check .
```

See [form contract](docs/FORM_CONTRACT.md), [architecture](docs/ARCHITECTURE.md), and [migration notes](docs/UPGRADE.md). The upstream archive did not contain authentic workbooks, a legacy database, or certificate templates. This release is a fresh schema and specification-derived fixtures, not a verified production data migration.

**Deployment boundary:** API binds to loopback by default, has no authentication or authorization, and must not be exposed publicly. Configure an authenticated reverse proxy, transport security, request-size limit and rate limits before shared use. The workbook limit applies after multipart parsing; the proxy must also cap full HTTP request bodies. Do not treat Excel metadata as authenticated identity.

## Consolidation

See [Cargo Flow absorption](docs/CONSOLIDATION.md), [workflow](docs/WORKFLOW.md), [Textloom review](docs/TEXTLOOM.md), and [Mergefolio](packages/mergefolio/README.md). Historical Cargo Flow diagrams are preserved under `docs/lineage/` as historical reference, not runnable workflow.
