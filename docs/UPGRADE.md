# Upgrade to 0.3.0

For an existing **0.2.0** database, stop API/scheduler, take a verified backup (SQLite online backup or stopped copy including any WAL), then run `uv run cargo-seal db upgrade`. Revision 0002 preserves intake rows and adds vessel identities based on the first recorded observation. It does not manufacture shipments, policies or coverage. Downgrading drops new workflow/evidence/draft tables; do not downgrade without backup. The sections below describe the historical 0.2.0 transition from the original archive. Vessel evidence and draft generation are restored in 0.3.0; see WORKFLOW.md.

# Upgrading the original Cargo Seal snapshot

The new release preserves the project name and XLSX intake intent. A new installable `src` layout replaces `app`. No existing database was supplied; do not point the new release at a live legacy database until its contents and migration mapping are assessed. Use a new database file and retain the old one. The old schema's per-entity commits, fuzzy party merges, default coverage creation and incomplete summary support could have created inconsistent historical state. Re-ingest original workbooks where available; do not reconstruct missing values from assumptions.

## Retired or deferred prototype behavior

- Coverage POST, flat JSON draft creation and certificate DOCX generation: not retained. They conflict with the XLSX-only request intake boundary, require unconfirmed coverage behavior, and depended on a missing `certificate.docx` template / mailmerge dependency.
- Empty policy and merge routers, CSV document intake and JSON seed import: not retained. No original CSV/JSON fixtures were present and user specified XLSX as the only ingestion route. Vessel document checks, classification provider lists and policy registries are deferred pending domain requirements and authoritative sources. The original archive should be retained for reference; no assertion that these concepts are unimportant.
- Old Jinja HTML upload response: replaced by structured JSON and OpenAPI docs; compatibility path aliases only, not compatibility of response bodies.
- Unused pandas, rapidfuzz, duplicate YAML configuration, incomplete Alembic setup and unsafe temp file workflow: removed.

## PostgreSQL transition

Persistence already uses SQLAlchemy 2 and Alembic without SQLite-specific DML. SQLite tuning is isolated in `persistence/database.py`. Later: install `cargo-seal[postgres]`, use a `postgresql+psycopg://...` URL, run migrations on an empty PostgreSQL database, transfer and verify existing data (including IDs/sequences, BLOB SHA-256, decimal strings and UTC timestamps), add PostgreSQL integration tests and decide whether to change decimal strings to NUMERIC and timestamps to TIMESTAMPTZ. Review database permissions, isolation, indexes and concurrency. PostgreSQL behavior and data transfer have not been tested in this release; this is a planned small adapter change plus a deliberate data migration, not a claim of production portability.

## Operational limitations

No real customer workbooks, business approval rules, legacy DB, or deployment environment were supplied. No user authentication or retention/backup automation is included. Scheduler reports latest due week on restart, not an unlimited backlog; use manual backfill for older missed weeks. Local filesystem atomic hard links are required for concurrent no-clobber publication; use a normal local disk. Do not share reports outside authorized recipients. Run the API and scheduler under an appropriate process supervisor; no email delivery is configured.
