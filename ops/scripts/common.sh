#!/usr/bin/env bash
set -euo pipefail
ROOT="${CARGO_SEAL_PROJECT_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
cd -- "$ROOT"
export CARGO_SEAL_CONFIG="${CARGO_SEAL_CONFIG:-$ROOT/config/settings.toml}"
run() { uv run cargo-seal "$@"; }
