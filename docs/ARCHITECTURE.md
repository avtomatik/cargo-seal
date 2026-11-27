# 0.3.0 supplement

The architecture below documents the original intake core from 0.2.0, still in use. 0.3.0 adds `workflow.py` (explicit shipment/chain assignment and vessel evidence), `drafts.py` (non-binding document generation via local independent Mergefolio package), and Alembic revision 0002. See WORKFLOW.md and CONSOLIDATION.md. New tables: vessels, vessel_documents, shipments, shipment_chains, document_drafts. No coverage table or policy issuance.

# Architecture

A modular monolith, with no service mesh, message broker, or speculative workflow framework.

```text
XLSX --> ingestion/contracts + ingestion/excel --> domain.Declaration
              ^                                      |
        versioned TOML                               v
CLI or FastAPI -----------------------------> IntakeService
                                                     |
                                           repository + unit of work
                                                     |
                                     SQLAlchemy / SQLite / Alembic
                                                     |
                                      reporting + weekly scheduler
```

## Boundaries

- **Domain:** source observations (`Declaration`, `BillOfLading`); decimal arithmetic independent of SQL and HTTP. No underwriting behavior inferred from a spreadsheet.
- **Ingestion:** format limits, ordered layout identification, normalization, typed parsing; no database calls. Bundled TOML defines schema variants.
- **Service:** hash, validation, transaction ownership, duplicate replay behavior; no HTTP-specific exceptions.
- **Persistence:** models and query methods, with schema migration separate from startup. `insurance_requests` records the received document as a distinct submission; `source_workbooks` stores original bytes; `bills_of_lading` stores row-level observations. Unique source hash + foreign keys. Snapshot summary JSON preserves all version-specific fields; deal, IMO and receipt time indexed for retrieval. No canonical vessel/entity master data yet: a vessel's name/build date or insured identity can be disputed or change, and silent fuzzy reconciliation was unsafe.
- **Reporting:** read-only register aggregation by receipt timestamp. Separate scheduler avoids duplicated timers across web workers. JSON is the canonical report; XLSX is derived. Atomic publication per file; not a distributed transaction across two output files.
- **Runtime:** composition root, explicit settings and lifecycle. CLI/API are adapters to the same intake service.

## Design decisions

1. An insurance request is not a policy or issued coverage. The original code auto-created coverage with no policy and treated a valuation basis as a margin; this is replaced with observations pending confirmed domain semantics.
2. Exact bytes are the idempotency key, not deal number. A changed submission is retained, even for the same deal. This supports later amendment/reconciliation work without losing data. Reports may count multiple versions of one real request. No semantic deduplication until the amendment rules are agreed.
3. SQLite stores exact decimal strings; arithmetic uses Decimal with a local precision of 50. No floats for persistence or aggregates. For PostgreSQL, the portable schema can initially keep the text representation or migrate to NUMERIC after precision constraints are agreed.
4. Ingestion commits once after validation. A write failure rolls back request, workbook and lines together. Invalid uploads are not retained; accepted source files are retained indefinitely until a data-retention policy is agreed.
5. No synthetic coverage, placeholder party identity, external vessel lookups, or policy matching.

## Next domain pass

Separate business case/request identity from submission revision; model relationships between cargo interests, named insureds, assureds and beneficiaries; determine voyage/shipment and BL cardinality; determine request lifecycle, policy eligibility, coverage binding, valuation and premium basis; distinguish vessel evidence from underwriting checks. Model decisions as explicit application operations once the real process and invariants are known. Do not infer an issued certificate or coverage from a declaration alone.
