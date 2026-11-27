import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.skipif(
    shutil.which("bash") is None or os.name == "nt", reason="Requires Bash"
)
def test_showcase_runs_from_outside_project(tmp_path):
    root = Path(__file__).resolve().parents[1]
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    # Real CLI with the installed test dependencies; only uv resolution is replaced.
    fake_uv = fake_bin / "uv"
    fake_uv.write_text(
        f'#!/usr/bin/env bash\nset -euo pipefail\n[[ "$1 $2" == "run cargo-seal" ]]\nshift 2\nexec "{sys.executable}" -m cargo_seal "$@"\n'
    )
    fake_uv.chmod(0o755)
    env = dict(
        os.environ,
        PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        PYTHONPATH=os.pathsep.join(
            [str(root / "src"), str(root / "packages/mergefolio/src")]
        ),
        CARGO_SEAL_PROJECT_DIR=str(root),
    )
    result = subprocess.run(
        ["bash", str(root / "ops/scripts/showcase.sh")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert '"duplicate": false' in result.stdout
    assert '"duplicate": true' in result.stdout
    assert "Showcase succeeded" in result.stdout
