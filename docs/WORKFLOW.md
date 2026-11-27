# Workflow, evidence, drafts and deployment

## Intake, shipment and chain

Only an XLSX declaration creates a request. Evidence upload and draft generation are supplementary operations, not alternate routes for request ingestion. A request is an immutable source observation. A shipment is explicitly assigned from a request (`POST /api/requests/{id}/shipment` with `{}` or `{"chain_id":"..."}`). A new chain is created atomically if omitted; a request can be assigned only once, and exact replay returns the same assignment. A different explicit chain on replay is a conflict. Chain and shipment statuses currently remain OPEN and DRAFT; approval, revision identity, cancellation and merging require business rules. Request and shipment identities differ; the old numeric GET alias remains for compatibility but new clients use `/api/requests/{id}` or `/api/shipments/{uuid}`.

## Vessel registry

The validated IMO is the identity. Initial registry metadata comes from the first stored request, not an external vessel authority. Later declarations preserve their own observations; metadata edits via `PUT /api/vessels/{imo}` are explicit. This endpoint can also register a vessel before a request arrives. Values for GT/DWT are nonnegative decimal strings. It is not a sanctions, class, seaworthiness or eligibility check.

```sh
uv run cargo-seal add-evidence 9999993 pi_policy /path/to/pi.pdf --provider 'Example Club' --number PI-123 --issued-on 2026-01-01 --expires-on 2026-12-31
```

Use `GET /api/vessels/{imo}?as_of=2026-11-26` to see the evidence register. Categories: `pi_policy`, `hm_policy`, `class_certificate`, `class_report`, `q88`. P&I and classification certificates are the default required categories, H&M optional, based on the requested workflow and original check. Date status is `within_dates`, `expired`, `not_yet_valid` or `expiry_unknown`; expiry is inclusive. `within_dates` is not authenticity or approval; a missing issue date does not imply known inception. An explicit date is required to interpret historical status consistently. A missing expiry is never assumed valid. Exact byte replays return the existing record if metadata matches; different metadata conflicts rather than silently rewriting evidence. Renewals use new bytes; correction/revocation history is deferred. The original CSV loader's single `date` field is ambiguous (old validity logic treated it as expiry); do not migrate it without confirmation. Old hard-coded approved class providers are retained solely for historical review in `lineage/legacy-class-providers.toml`. They are not current authoritative lists. Configure `[vessels].agreed_class_providers` only after review: `provider_on_configured_class_list` reports an exact normalized name match (null when not configured, not applicable, or provider absent). This is not approval or underwriting eligibility. The `cargo-seal vessel IMO --as-of YYYY-MM-DD` command exposes the same register. A later pass can introduce versioned underwriting eligibility.

Only PDF attachment signature and size are checked. No parsing, content sanitization, signature verification, malware scan or issuer validation is claimed. Treat evidence as untrusted attachments; download rather than inline. Documents are stored as BLOBs and linked by IMO. `GET /api/vessels/{imo}/documents/{id}/source` retrieves exact original bytes.

## Word drafts

```sh
uv run cargo-seal ingest fixtures/forms/declaration-v22.xlsx
uv run cargo-seal draft 1 fixtures/templates/request-draft.docx /tmp/request-draft.docx --repeat-bills
```

Use an isolated demonstration database, not production. The template is synthetic and uses real Word MERGEFIELDs, not Jinja placeholders. Insert fields using Word's Insert > Quick Parts > Field > MergeField. It must contain a visible `draft_status` field in the main document. The service refuses an absent field and prevents replacing its value; trusted template authors are responsible for visibility (not hidden styling). `--repeat-bills` duplicates the single table row with `bl_number` as anchor; omit for a scalar list of BL numbers and dates. Source observations, `request_id`, `year_built`, combined `loadport`/`disport`, `total_weight_mt`, `total_value_usd_100`, `bl_number`, `bl_date`, and `draft_status` are available; per-row fields are `bl_number`, `bl_date`, `bl_product`, `bl_weight_mt`, `bl_value_usd_100`, `bl_volume_bbl`. A missing value causes a strict merge error unless explicitly supplied (or the template omits that field). No policy or coverage is created.

For extra draft-only fields, use `--overrides draft-fields.json`. Example (fictional):

```json
{"policy_number":"PROPOSED-001","policy_date":"2026-11-26","beneficiary":"To order","draft_premium":"Pending review"}
```

Known source observations cannot be overridden. To represent a proposed value different from the declaration, use a separate `proposed_*` or `draft_*` field. Overrides for absent values are persisted separately as explicitly supplied context. Currency, declared insured amount and USD BL total remain distinct; no automatic premium, risk rate or valuation uplift is calculated. The service stores the exact template and rendered DOCX, SHA-256 of both, values and repeat rows. A new draft is a new version; no issuance occurs. API uses multipart `template`, `overrides` (JSON string), and `repeat_bills` boolean. DOCX templates must be trusted and within Mergefolio's documented subset. It is not a Word rendering engine.

## Docker

`docker compose up --build -d` starts migration, API and scheduler. One image, one named volume, no broker/database service. The non-root runtime owns `/app/var`; config is read-only. `docker compose exec api cargo-seal db check` verifies the migration; `docker compose logs -f scheduler` shows reporting. For backups, stop services and back up the named volume including the database and reports. Never use `docker compose down -v` unless deliberately discarding data. Custom form config files need their own mount; use relative storage paths pointing into `/app/var`. The scheduler still reports accepted intake, not vessel compliance, exposure or premium; no email is sent. A real Docker run remains to be verified in CI. Registry resolution is not locked yet; produce `uv.lock` in a networked environment, commit it and adapt Docker build to frozen installation before production. API and draft uploads are local/trusted only; add authentication, authorization, resource quotas, evidence scanning, proper backups and audit trails before deploying beyond localhost.
