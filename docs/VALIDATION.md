# Release verification — 0.3.0

Executed with Python 3.13.5 and installed runtime packages, using the source checkout plus the local Mergefolio source:

- Cargo Seal: **49 passed, 1 skipped**. Includes all previous 0.2.0 regression tests, actual SQLite concurrency and transactions, five form layouts, report scheduling, schema parity, the 0001 → 0002 migration with populated intake, vessel evidence categories and date boundaries, configured classification provider matching, explicit shipment/chain idempotency and concurrent replay, draft persistence and retrieval, API round-trips, and out-of-tree CLI showcase (now includes draft generation).
- Mergefolio: **9 passed**. Includes simple/complex split-run fields, repeated table rows, Unicode, XML escaping, whitespace, field styles, header fields, missing values, invalid field instructions, malformed fields, external relationships, and empty rows.
- Textloom: adapter contract tested using a test-only stub; actual package integration test skipped because the real wheel/source cannot be downloaded in this environment. No stub or fallback shipped as runtime dependency.
- Generated example DOCX successfully via CLI; rendered with LibreOffice and visually inspected all pages (one page, correct draft notice and two BL lines). Synthetic template and generated example included.
- Both distribution wheels built locally with `python -m pip wheel --no-build-isolation --no-deps packages/mergefolio .`; metadata and migration resources inspected. No publishing performed.
- Compose and GitHub workflow YAML parsed locally. Docker daemon/CLI absent, so Docker build, Compose startup and actual container smoke checks are not verified; CI now exercises them.

Commands:

```sh
uv sync --extra dev
uv run pytest
uv run pytest packages/mergefolio/tests
uv run ruff check .
docker compose config --quiet
docker compose up --build -d
```

Not verified here: Textloom runtime, full online `uv sync` and `uv.lock`, Ruff, Python 3.14, Mergefolio's full Python 3.11–3.14 matrix, PostgreSQL, real customer templates/insurance documents, full deployment. Do not expose the unauthenticated API beyond a trusted local environment. CI covers dependency resolution, actual Textloom integration, Python 3.13/3.14, lint, and Docker smoke. The local out-of-tree operations test uses a shim for `uv` and actual CLI commands. No real data was included or fabricated as production data.
