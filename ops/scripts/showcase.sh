#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"
# Never contaminate the configured operational database.
DEMO=$(mktemp -d)
trap 'rm -rf -- "$DEMO"' EXIT
cat > "$DEMO/settings.toml" <<'TOML'
[storage]
database_url = "sqlite:///demo.sqlite3"
report_dir = "reports"
TOML
export CARGO_SEAL_CONFIG="$DEMO/settings.toml"
run db upgrade
run validate fixtures/forms/*.xlsx
run ingest fixtures/forms/*.xlsx
run ingest fixtures/forms/*.xlsx
# Use the latest due, completed week: showcase verifies an empty report;
# current-week submissions belong in next Monday's report.
run report
run shipment 1
run draft 1 fixtures/templates/request-draft.docx "$DEMO/request-draft.docx" --repeat-bills
run db check
printf 'Showcase succeeded; temporary data cleaned on exit.\n'
