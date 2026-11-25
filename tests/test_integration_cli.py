"""End-to-end CLI pipeline in subprocesses (as systemd would run it), synthetic data only."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(env, *args, ok=True):
    p = subprocess.run([sys.executable, "-m", "scanner.cli", *args], cwd=ROOT, env=env, capture_output=True, text=True)
    if ok:
        assert p.returncode == 0, p.stderr
    return p


def test_cli_pipeline(tmp_path):
    env = {**os.environ, "SCANNER_DB_PATH": str(tmp_path / "s.db"), "SCANNER_LOCK_DIR": str(tmp_path / "locks"),
           "SCANNER_BACKUP_DIR": str(tmp_path / "bk"), "ALPACA_KEY_ID": "", "ALPACA_SECRET_KEY": ""}
    assert json.loads(run(env, "migrate").stdout)["schema_version"] >= 1
    seeded = json.loads(run(env, "seed-synthetic").stdout)
    assert seeded["daily"]["candidates"] >= 1
    assert "licence not confirmed" in run(env, "daily").stdout        # licence gate first
    run(env, "licence-confirm", "--note", "synthetic test")
    assert "disabled" in run(env, "daily").stdout                     # workers start disabled
    run(env, "worker-enable", "backup")
    b = json.loads(run(env, "backup").stdout.strip().splitlines()[-1])
    assert b["integrity_ok"] and not b["uploaded"]
    r = json.loads(run(env, "restore-check", b["file"], b["sha256"], str(tmp_path / "scratch.db")).stdout)
    assert r["integrity_ok"] and r["counts"]["bars"] > 0
    assert json.loads(run(env, "rollback-check", "1").stdout)["compatible"]
    hc = run(env, "health-check", ok=False)
    assert json.loads(hc.stdout)["realtime"] is False
    st = json.loads(run(env, "status").stdout)
    assert st["integrity_ok"] and st["realtime"] is False and st["counts"]["bars"] > 0
    # daily worker without credentials fails loudly, never silently
    run(env, "worker-enable", "daily")
    p = run(env, "daily", ok=False)
    assert p.returncode != 0 and "credentials" in (p.stdout + p.stderr)
