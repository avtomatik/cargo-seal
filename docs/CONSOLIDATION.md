# Cargo Flow → Cargo Seal: absorption ledger

Compared supplied Cargo Flow backend, tests, README, BPMN and DB diagram against Cargo Seal 0.2.0 and the original Cargo Seal archive. Cargo Flow is an early prototype, not the complete architecture described in its README. Its routes shadow same-named CRUD functions, and its shipment schema does not map `chain_uuid` to the model's `chain_id`. These are reasons to port intent and tests rather than copy code.

| Cargo Flow capability or concept | Cargo Seal 0.3.0 disposition |
|---|---|
| Shipment UUID | Implemented as portable UUID string, explicit assignment of an accepted request |
| Shipment chain UUID, multiple shipments | Implemented: default new OPEN chain, optionally attach to existing chain; no duplicate shipment per request |
| Shipment DRAFT status | Implemented; approval/cancellation transitions intentionally deferred |
| Chain list/read/filter by chain | Implemented list/read, shipment filter; status transitions/filter deferred |
| Non-unique deal number | Already retained from workbook, not an identity key |
| Vessel IMO, name, build date, type, GT, DWT | Implemented registry; first observation retained and explicit metadata edit supported |
| Vessel evidence categories | Implemented P&I, H&M, class certificate, class report, Q88, PDF attachment and expiry observations |
| Document provider / number / date | Implemented provider and number as observed strings; separate issue and expiry dates |
| Company, port, operator master data | Source-scoped observations already retained. Canonical entity resolution and roles deferred, not inferred by string equality |
| Bill of lading | Existing exact-decimal source rows preserved; unit price, currency conversion and exchange-rate semantics deferred (input has explicitly USD-valued column) |
| Policy and coverage model | Concept retained here and original diagram; no issuance/coverage persistence yet. Explicit extra draft fields can be supplied, with provenance, without binding insurance |
| DOCX draft | Restored using separately packaged Mergefolio; no original Word template supplied |
| PDF generated report | README/BPMN proposal only; not implemented in Flow or imported |
| Email/frontend ingestion | Proposed only; intentionally excluded by XLSX-only request intake. API upload remains available |
| RabbitMQ/Celery, Redis, Prometheus/Grafana, email notifications | README/BPMN proposals, no code supplied; intentionally not included in this release |
| Audit logging | Immutable request/document bytes and draft context hashes; not full actor/security audit logging |
| PostgreSQL | Deferred as requested; portable schema, no PostgreSQL-specific UUID types |

The original diagram and BPMN are preserved in `lineage/`, alongside README and original MIT license. They are not runnable process definitions and do not describe the current architecture. No existing Cargo Flow database or real templates were supplied. Archive Cargo Flow if it contains no unique runtime data, retain its Git history and verify any external assets first. If a live database exists, migrate its data explicitly before retirement. No claim of complete behavioral parity or production readiness is made.
