import json
import os
import subprocess
from datetime import datetime, timezone

import pytest

from scanner import cli
from scanner.backup import create_backup, restore_to_scratch, upload_oci
from scanner.db import kv_set, upsert_bars
from scanner.workers import AlreadyRunning, WorkerDisabled, run_daily, single_instance, worker_run
from tests.conftest import FakeAlpaca, seed_symbols, synth_daily

UTC = timezone.utc


def test_backup_restore_roundtrip(settings, conn, tmp_path):
    seed_symbols(conn, ["AAA", "BBB"])
    meta = create_backup(settings.db_path, settings.backup_dir, keep_local=2)
    assert meta["integrity_ok"] and len(meta["sha256"]) == 64 and meta["counts"]["symbols"] == 2
    out = restore_to_scratch(meta["file"], meta["sha256"], str(tmp_path / "scratch" / "r.db"))
    assert out["integrity_ok"] and out["counts"]["symbols"] == 2


def test_restore_never_overwrites_and_checks_sha(settings, conn, tmp_path):
    meta = create_backup(settings.db_path, settings.backup_dir)
    with pytest.raises(FileExistsError):
        restore_to_scratch(meta["file"], meta["sha256"], settings.db_path)
    with pytest.raises(ValueError):
        restore_to_scratch(meta["file"], "0" * 64, str(tmp_path / "x.db"))


def test_local_retention_bounded(settings, conn, monkeypatch):
    from scanner import backup
    stamps = iter(["20250101T000001Z", "20250101T000002Z", "20250101T000003Z"])
    class FakeNow:
        def strftime(self, f): return next(stamps)
    monkeypatch.setattr(backup, "utcnow", lambda: FakeNow())
    monkeypatch.setattr(backup, "iso", lambda d: "x")
    for _ in range(3):
        meta = create_backup(settings.db_path, settings.backup_dir, keep_local=2)
    files = sorted(os.listdir(settings.backup_dir))
    assert len([f for f in files if f.endswith(".db.gz")]) == 2
    assert meta["pruned"] == ["scanner-20250101T000001Z.db.gz"]


def test_upload_uses_instance_principal_no_overwrite(tmp_path):
    calls = []
    f = tmp_path / "scanner-x.db.gz"; f.write_bytes(b"x"); (tmp_path / "scanner-x.db.gz.sha256").write_text("y")
    upload_oci(str(f), "bkt", runner=lambda cmd, **kw: calls.append(cmd))
    assert all("instance_principal" in c and "--no-overwrite" in c for c in calls) and len(calls) == 2


def test_worker_gating_and_single_instance(settings, conn):
    kv_set(conn, "licence.alpaca_storage.confirmed", "true")
    with pytest.raises(WorkerDisabled):
        with worker_run(conn, settings, "daily"):
            pass
    kv_set(conn, "worker.daily.enabled", "true")
    with worker_run(conn, settings, "daily") as info:
        info["x"] = 1
        with pytest.raises(AlreadyRunning):
            with single_instance(settings.lock_dir, "heavy"):
                pass
    row = conn.execute("SELECT status FROM worker_runs ORDER BY id DESC LIMIT 1").fetchone()
    assert row[0] == "ok"


def test_worker_failure_recorded(settings, conn):
    kv_set(conn, "licence.alpaca_storage.confirmed", "true")
    with pytest.raises(ZeroDivisionError):
        with worker_run(conn, settings, "daily", force=True):
            1 / 0
    assert conn.execute("SELECT status FROM worker_runs").fetchone()[0] == "failed"


def test_run_daily_end_to_end(settings, conn, cal):
    from datetime import date
    seed_symbols(conn, ["HOT", "FLAT"])
    store = {("HOT", "1Day"): synth_daily(cal, "HOT", date(2025, 11, 26), 30, last_vol=1_000_000, last_close=11),
             ("FLAT", "1Day"): synth_daily(cal, "FLAT", date(2025, 11, 26), 30)}
    out = run_daily(conn, FakeAlpaca(store), settings, datetime(2025, 11, 26, 22, 0, tzinfo=UTC))
    assert out["ok"] == 2 and out["scan"]["candidates"] == 1 and out["scan"]["top"] == ["HOT"]
    assert out["evaluation"]["ok"] is True          # evaluation refreshed after the daily scan
    assert conn.execute("SELECT 1 FROM kv WHERE key='evaluation.latest'").fetchone()


def test_cli_disabled_worker_skips(settings, monkeypatch, capsys):
    monkeypatch.setenv("SCANNER_DB_PATH", settings.db_path)
    monkeypatch.setenv("SCANNER_LOCK_DIR", settings.lock_dir)
    assert cli.main(["daily"]) == 0
    assert "licence not confirmed" in capsys.readouterr().out
    cli.main(["licence-confirm", "--note", "t"]); capsys.readouterr()
    assert cli.main(["daily"]) == 0
    assert "disabled" in capsys.readouterr().out


def test_cli_token_and_status(settings, monkeypatch, capsys):
    monkeypatch.setenv("SCANNER_DB_PATH", settings.db_path)
    cli.main(["token-new"])
    tok = json.loads(capsys.readouterr().out)
    import hashlib
    assert hashlib.sha256(tok["token"].encode()).hexdigest() == tok["sha256"]
    assert cli.main(["status"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["integrity_ok"] is True


def test_redaction_filter():
    import logging
    f = cli.RedactFilter(["SECRETKEY123"])
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "key=%s", ("SECRETKEY123",), None)
    f.filter(rec)
    assert "SECRETKEY123" not in rec.getMessage()


def test_seed_synthetic_and_refuses_real(settings, conn):
    from datetime import date
    from scanner.synthetic import seed
    out = seed(conn, settings, session=date(2025, 11, 26))
    assert out["daily"]["candidates"] >= 1 and out["intraday"]["with_data"] >= 1
    conn.execute("INSERT INTO bars VALUES('SYNA','1Day','2020-01-02T05:00:00Z','2020-01-02',1,1,1,1,1,NULL,NULL,'sip','x')")
    with pytest.raises(RuntimeError):
        seed(conn, settings)


def test_restore_drill_ok_and_cleans_up(settings, conn):
    from pathlib import Path
    from scanner.backup import restore_drill
    seed_symbols(conn, ["AAA", "BBB"])
    meta = create_backup(settings.db_path, settings.backup_dir)
    d = restore_drill(meta, settings.backup_dir)
    assert d["ok"] and d["integrity_ok"] and d["mismatched_tables"] == []
    assert not list(Path(settings.backup_dir).glob(".restore-drill-*"))   # scratch copy removed


def test_restore_drill_detects_corruption_and_health_reports_it(settings, conn):
    from pathlib import Path
    from scanner.backup import restore_drill
    from scanner.health import health_check
    meta = create_backup(settings.db_path, settings.backup_dir)
    bad = dict(meta, counts={**meta["counts"], "symbols": 999})     # snapshot disagrees with restored copy
    d = restore_drill(bad, settings.backup_dir)
    assert not d["ok"] and d["mismatched_tables"] == ["symbols"]
    Path(meta["file"]).write_bytes(b"garbage")                      # checksum mismatch -> recorded, not raised
    d2 = restore_drill(meta, settings.backup_dir)
    assert not d2["ok"] and "checksum" in d2["error"]
    assert not list(Path(settings.backup_dir).glob(".restore-drill-*"))
    kv_set(conn, "worker.backup.enabled", "true")
    kv_set(conn, "backup.restore_drill", json.dumps(d2))
    assert any("restore drill failed" in p for p in health_check(conn, settings)["problems"])


def test_backup_worker_runs_restore_drill(settings, conn, monkeypatch, capsys):
    kv_set(conn, "worker.backup.enabled", "true")
    seed_symbols(conn, ["AAA"])
    assert cli.main(["--db", settings.db_path, "backup"]) == 0
    row = conn.execute("SELECT value FROM kv WHERE key='backup.restore_drill'").fetchone()
    assert row and json.loads(row[0])["ok"] is True
