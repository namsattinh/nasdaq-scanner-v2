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


PAR = "https://objectstorage.ap-sydney-1.oraclecloud.com/p/SECRETTOKEN123/n/ns/b/nsv2-backups/o/"


def _mock(handler):
    import httpx
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_upload_par_streams_with_md5_and_no_overwrite(settings, conn):
    import base64, hashlib
    from scanner.backup import upload_par
    meta = create_backup(settings.db_path, settings.backup_dir)
    seen = []

    def handler(req):
        body = req.read()
        assert req.method == "PUT" and req.headers["If-None-Match"] == "*"
        assert req.headers["Content-MD5"] == base64.b64encode(hashlib.md5(body).digest()).decode()
        seen.append(req.url.path)
        import httpx
        return httpx.Response(200)
    name = upload_par(meta["file"], PAR, client=_mock(handler))
    assert name == f"db/{meta['file_name']}"
    assert [p.split("/o/")[1] for p in seen] == [name, name + ".sha256"]


def test_upload_par_errors_never_contain_the_url(settings, conn):
    import httpx
    from scanner.backup import UploadError, upload_par
    meta = create_backup(settings.db_path, settings.backup_dir)
    with pytest.raises(UploadError) as e:
        upload_par(meta["file"], PAR, client=_mock(lambda r: httpx.Response(404)))
    assert "SECRETTOKEN123" not in str(e.value) and "404" in str(e.value)
    calls = []

    def flaky(r):
        calls.append(1)
        raise httpx.ConnectError("boom " + str(r.url))
    with pytest.raises(UploadError) as e:
        upload_par(meta["file"], PAR, client=_mock(flaky), attempts=2, pause=0)
    assert "SECRETTOKEN123" not in str(e.value) and len(calls) == 2
    with pytest.raises(UploadError):
        upload_par(meta["file"], "http://example.com/x", client=_mock(lambda r: httpx.Response(200)))
    # 412 = object already exists (re-run): treated as done, never overwritten
    assert upload_par(meta["file"], PAR, client=_mock(lambda r: httpx.Response(412)))


def test_backup_worker_offsite_failure_keeps_local_backup_and_health_reports(settings, conn, monkeypatch, capsys):
    import dataclasses
    import scanner.backup as b
    from scanner.health import health_check
    monkeypatch.setenv("BACKUP_PAR_URL", PAR)

    def fail(*a, **k):
        raise b.UploadError("upload of db/x refused: HTTP 403 (PAR expired or wrong?)")
    monkeypatch.setattr(b, "upload_par", fail)
    kv_set(conn, "worker.backup.enabled", "true")
    assert cli.main(["--db", settings.db_path, "backup"]) == 0
    row = conn.execute("SELECT uploaded FROM backups ORDER BY id DESC LIMIT 1").fetchone()
    assert row[0] == 0                                                    # local backup recorded anyway
    s2 = dataclasses.replace(settings, backup_par_url=PAR)
    probs = health_check(conn, s2)["problems"]
    assert any("off-VM upload failed" in p and "403" in p for p in probs)
    assert all("SECRETTOKEN123" not in p for p in probs)
    monkeypatch.setattr(b, "upload_par", lambda f, u, **k: "db/ok")
    assert cli.main(["--db", settings.db_path, "backup"]) == 0
    assert not any("off-VM" in p for p in health_check(conn, s2)["problems"])


def test_evaluation_runs_weekly_not_daily(settings, conn, cal):
    from scanner.workers import refresh_evaluation
    first = refresh_evaluation(conn, cal, settings)
    assert first["ok"] and "skipped" not in first
    again = refresh_evaluation(conn, cal, settings)
    assert "skipped" in again                                  # within 6 days: not recomputed
    assert "skipped" not in refresh_evaluation(conn, cal, settings, force=True)
