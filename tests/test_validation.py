"""Final-validation tests: hand-computed expected values, edge cases, crash recovery, data safety."""
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from scanner import indicators as ind
from scanner.alpaca import AlpacaClient
from scanner.collector import Collector
from scanner.db import iso, kv_set
from scanner.health import health_check, selftest
from scanner.indicators import Bar
from scanner.market_calendar import MarketCalendar
from tests.conftest import FakeAlpaca, seed_symbols, synth_daily

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2025, 11, 26, 22, 0, tzinfo=UTC)


# ---------- formulas vs hand-computed values ----------
def test_mfi_hand_computed():
    # TP: 10, 11, 10.5, 12 ; volumes 100 each (first bar is reference only)
    bars = [Bar("0", 10, 10, 10, 10, 100), Bar("1", 11, 11, 11, 11, 100),
            Bar("2", 10.5, 10.5, 10.5, 10.5, 100), Bar("3", 12, 12, 12, 12, 100)]
    # pos = 11*100 + 12*100 = 2300 ; neg = 10.5*100 = 1050 ; MFI = 100 - 100/(1+2300/1050)
    assert ind.mfi(bars, 3) == pytest.approx(100 - 100 / (1 + 2300 / 1050))


def test_cmf_hand_computed():
    # MFMs: +1 (close=high), -1 (close=low), 0 (mid); vols 100, 300, 600
    bars = [Bar("0", 1, 2, 1, 2, 100), Bar("1", 1, 2, 1, 1, 300), Bar("2", 1, 2, 1, 1.5, 600)]
    assert ind.cmf(bars, 3) == pytest.approx((100 - 300 + 0) / 1000)


def test_daily_rvol_and_move_hand_computed():
    prior = [100_000] * 10 + [300_000] * 10   # mean 200,000
    assert ind.daily_rvol(500_000, prior) == pytest.approx(2.5)
    assert ind.avg_volume(prior) == pytest.approx(200_000)
    assert ind.pct_change(10.6, 10.0) == pytest.approx(0.06)
    assert ind.pct_change(10.0, 0) is None


def test_pressure_proxy_hand_computed():
    assert ind.close_location(110, 100, 107.5) == pytest.approx(0.5)


# ---------- calendar edge cases ----------
cal = MarketCalendar()


@pytest.mark.parametrize("d,trading,early", [
    (date(2026, 1, 1), False, False), (date(2026, 4, 3), False, False),   # New Year, Good Friday
    (date(2026, 6, 19), False, False), (date(2026, 7, 3), False, False),   # Juneteenth, Jul 4 observed
    (date(2026, 11, 27), True, True), (date(2026, 12, 24), True, True),    # early closes
    (date(2026, 12, 25), False, False), (date(2027, 12, 24), False, False),  # Xmas Sat -> Fri 24 holiday
    (date(2027, 12, 31), True, False),                                      # Jan 1 2028 Saturday: open
    (date(2027, 7, 5), False, False),                                       # Jul 4 2027 Sunday -> Mon
])
def test_calendar_matrix(d, trading, early):
    s = cal.session(d)
    assert (s is not None) == trading
    if s:
        assert s.early_close == early


def test_early_close_intraday_bars_end_at_13_et(conn, settings):
    seed_symbols(conn, ["AAA"])
    d = date(2025, 11, 28)
    t, bars = datetime(2025, 11, 28, 14, 30, tzinfo=UTC), []
    while t < datetime(2025, 11, 28, 21, 0, tzinfo=UTC):  # vendor returns after-close bars too
        bars.append({"t": iso(t), "o": 1, "h": 1, "l": 1, "c": 1, "v": 10})
        t += timedelta(minutes=5)
    Collector(conn, FakeAlpaca({("AAA", "5Min"): bars}), cal, settings).collect("5Min", ["AAA"], datetime(2025, 11, 28, 23, 0, tzinfo=UTC))
    assert conn.execute("SELECT MAX(ts) FROM bars").fetchone()[0] == "2025-11-28T17:55:00Z"


# ---------- crash recovery: failure mid-batch leaves no partial ingest ----------
def test_crash_mid_batch_rolls_back_everything(conn, settings, monkeypatch):
    syms = ["AAA", "BBB"]
    seed_symbols(conn, syms)
    store = {(s, "1Day"): synth_daily(cal, s, date(2025, 11, 26), 30) for s in syms}
    col = Collector(conn, FakeAlpaca(store), cal, settings)
    import scanner.collector as c
    real = c.upsert_bars
    calls = {"n": 0}

    def boom(conn_, rows):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real(conn_, rows)
    monkeypatch.setattr(c, "upsert_bars", boom)
    with pytest.raises(OSError):
        col.collect("1Day", syms, NOW)
    assert conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM scan_state").fetchone()[0] == 0
    monkeypatch.setattr(c, "upsert_bars", real)
    res = col.collect("1Day", syms, NOW)  # resumes from scratch cleanly
    assert res.bars_written == 60 and not res.failed


def test_duplicate_vendor_rows_do_not_duplicate(conn, settings):
    seed_symbols(conn, ["AAA"])
    bars = synth_daily(cal, "AAA", date(2025, 11, 26), 25)
    Collector(conn, FakeAlpaca({("AAA", "1Day"): bars + bars}), cal, settings).collect("1Day", ["AAA"], NOW)
    assert conn.execute("SELECT COUNT(*) FROM bars").fetchone()[0] == 25


# ---------- throttle ----------
def test_client_throttle():
    t = {"now": 0.0}
    slept = []

    class Http:
        def get(self, url, params, headers):
            import httpx
            return httpx.Response(200, json={"bars": {}, "next_page_token": None})
    c = AlpacaClient("k", "s", http=Http(), sleep=lambda x: (slept.append(x), t.__setitem__("now", t["now"] + x)),
                     min_interval_s=0.5, clock=lambda: t["now"])
    c.get_bars(["A"], "1Day", "a", "b")
    c.get_bars(["A"], "1Day", "a", "b")
    assert slept == [0.5]


def test_feed_must_be_sip():
    with pytest.raises(ValueError):
        AlpacaClient("k", "s", feed="iex")


def test_thresholds_configurable(monkeypatch):
    from scanner.config import Settings
    monkeypatch.setenv("SCAN_RVOL_MIN", "2.0")
    monkeypatch.setenv("ELIG_PRICE_MIN", "2")
    s = Settings()
    assert s.thresholds.rvol_min == 2.0 and s.eligibility.price_min == 2.0
    monkeypatch.delenv("SCAN_RVOL_MIN")
    assert Settings().thresholds.rvol_min == 1.5


# ---------- health / selftest ----------
def test_health_check_flags_stale_and_failures(conn, settings):
    assert health_check(conn, settings, NOW)["ok"]  # nothing enabled -> nothing to check
    kv_set(conn, "worker.daily.enabled", "true")
    kv_set(conn, "worker.backup.enabled", "true")
    conn.execute("UPDATE kv SET updated_at='2025-01-01T00:00:00Z' WHERE key='worker.backup.enabled'")  # enabled long ago
    out = health_check(conn, settings, NOW)
    assert not out["ok"] and any("daily scan stale" in p for p in out["problems"])
    assert any("backup stale" in p for p in out["problems"])


def test_selftest_with_fake(conn, settings):
    seed_symbols(conn, ["AAPL"])
    d = date(2025, 11, 26)
    s = cal.session(d)
    t, intr = s.open_utc, []
    while t < s.close_utc:
        intr.append({"t": iso(t), "o": 1, "h": 1, "l": 1, "c": 1, "v": 1})
        t += timedelta(minutes=5)
    fake = FakeAlpaca({("AAPL", "1Day"): synth_daily(cal, "AAPL", d, 30), ("AAPL", "5Min"): intr})
    import scanner.health as h
    real_now = h.utcnow
    h.utcnow = lambda: NOW
    try:
        out = selftest(conn, fake, settings, directory_text="Symbol|Security Name\n")
    finally:
        h.utcnow = real_now
    assert out["checks"]["alpaca_sip_daily"]["ok"] and out["checks"]["alpaca_sip_5min"]["ok"]
    assert not out["checks"]["nasdaq_directory"]["ok"]  # bad directory detected
    assert out["realtime"] is False


# ---------- data safety: nothing deletes history ----------
PROTECTED = ("bars", "alerts", "symbols", "symbol_archive", "backups", "worker_runs", "scan_runs")


def test_no_code_deletes_historical_tables():
    pat = re.compile(r"(DELETE\s+FROM|DROP\s+TABLE|TRUNCATE)\s+(\w+)", re.I)
    for f in list((ROOT / "scanner").rglob("*.py")) + list((ROOT / "scanner").rglob("*.sql")):
        for m in pat.finditer(f.read_text()):
            assert m.group(2).lower() not in PROTECTED, f"{f}: {m.group(0)}"


ALLOWED_RM = {
    'rm -f "$scratch" "$scratch-wal" "$scratch-shm"',  # rehearsal copy only
    'rm -f "$f"',                                       # incoming release tarball only
    'rm -rf /tmp/scanner-setup',                        # temporary setup bundle on the VM
    'rm -r "$tmp"',                                     # mktemp download dir (uv/caddy) in setup_host
    'rm -rf "$stage"',                                  # mktemp staging dir of build_release.sh (CI runner)
}


def test_deploy_scripts_never_remove_data():
    """Every rm in deploy scripts must be on the reviewed allowlist (no recursive deletes, no live DB)."""
    for f in (ROOT / "deploy").rglob("*"):
        if not f.is_file():
            continue
        for line in f.read_text(errors="ignore").splitlines():
            code = line.split("#", 1)[0]
            for m in re.finditer(r"\brm\s+[^;&|]*", code):
                assert m.group(0).strip() in ALLOWED_RM, f"{f.name}: unreviewed rm: {m.group(0)!r}"
            assert "DROP TABLE" not in code.upper() and "DELETE FROM" not in code.upper(), f"{f.name}: {line}"


def test_repo_contains_no_databases_or_env_files():
    import subprocess
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    bad = [f for f in files if re.search(r"\.(db|sqlite3?|pem|key|p12)$|(^|/)\.env$|scanner\.env$", f)]
    assert bad == []


# ---------- Alpaca data-storage licence gate ----------
def test_licence_gate_blocks_collection_even_forced(conn, settings):
    from scanner.workers import LicenceNotConfirmed, worker_run
    kv_set(conn, "worker.daily.enabled", "true")
    for w in ("daily", "intraday"):
        with pytest.raises(LicenceNotConfirmed):
            with worker_run(conn, settings, w, force=True):
                pass
    with worker_run(conn, settings, "universe", force=True):  # public Nasdaq directory: not gated
        pass
    kv_set(conn, "licence.alpaca_storage.confirmed", "true")
    with worker_run(conn, settings, "daily"):
        pass


def test_cli_licence_confirm_and_status(settings, monkeypatch, capsys):
    import json as _json
    from scanner import cli
    monkeypatch.setenv("SCANNER_DB_PATH", settings.db_path)
    monkeypatch.setenv("SCANNER_LOCK_DIR", settings.lock_dir)
    cli.main(["worker-enable", "daily"]); capsys.readouterr()
    cli.main(["daily", "--force"])
    assert "licence not confirmed" in capsys.readouterr().out
    cli.main(["licence-confirm", "--note", "test"]); capsys.readouterr()
    cli.main(["status"])
    assert _json.loads(capsys.readouterr().out)["licence"]["alpaca_storage_confirmed"] is True


# ---------- low-memory concurrency rules ----------
def test_heavy_jobs_never_run_concurrently(conn, settings):
    from scanner.workers import AlreadyRunning, worker_run
    kv_set(conn, "licence.alpaca_storage.confirmed", "true")
    for w in ("universe", "daily", "intraday", "backup"):
        kv_set(conn, f"worker.{w}.enabled", "true")
    with worker_run(conn, settings, "daily"):
        for other in ("intraday", "backup", "universe"):
            with pytest.raises(AlreadyRunning):
                with worker_run(conn, settings, other):
                    pass
        with pytest.raises(AlreadyRunning):  # bounded wait then give up
            with worker_run(conn, settings, "backup", wait_seconds=0.1):
                pass


def test_cli_wait_lock_timeout_exit_code(settings, monkeypatch, capsys):
    from scanner import cli
    from scanner.workers import single_instance
    monkeypatch.setenv("SCANNER_DB_PATH", settings.db_path)
    monkeypatch.setenv("SCANNER_LOCK_DIR", settings.lock_dir)
    monkeypatch.setenv("SCANNER_BACKUP_DIR", settings.backup_dir)
    cli.main(["migrate"])
    with single_instance(settings.lock_dir, "heavy"):
        assert cli.main(["backup", "--force", "--wait-lock", "0.1"]) == 75
        assert cli.main(["backup", "--force"]) == 0   # timer semantics: skip quietly
    assert cli.main(["backup", "--force", "--wait-lock", "1"]) == 0


def test_daily_metrics_streams_without_fetchall():
    src = (ROOT / "scanner" / "scan.py").read_text()
    body = src[src.index("def daily_metrics"):src.index("def run_daily_scan")]
    assert "fetchall" not in body and "groupby" in body


def test_resource_problem_detection():
    from scanner.health import resource_problems, system_stats
    st = system_stats("/tmp/x.db")
    assert "mem_total_mb" in st and "load_1m" in st
    bad = {"mem_available_mb": 40, "swap_total_mb": 2048, "swap_free_mb": 100, "oom_kills_since_boot": 3,
           "disk_free_mb": 1000}
    probs = resource_problems(bad, last_oom=1)
    assert len(probs) == 4
    assert resource_problems({"mem_available_mb": 500, "oom_kills_since_boot": 3}, last_oom=3) == []


def test_backup_health_grace_period_after_enabling(conn, settings):
    """A freshly enabled backup worker that has not run yet is not 'stale' (false alarm on day 0)."""
    from scanner.health import health_check
    kv_set(conn, "worker.backup.enabled", "true")          # enabled now
    out = health_check(conn, settings)
    assert not any("backup stale" in p for p in out["problems"])
    conn.execute("UPDATE kv SET updated_at='2020-01-01T00:00:00Z' WHERE key='worker.backup.enabled'")
    out = health_check(conn, settings)
    assert any("backup stale" in p for p in out["problems"])


def test_installer_previous_release_detection():
    src = (ROOT / "deploy" / "vm" / "nsv2-install").read_text()
    deploy_fn = src[src.index("deploy() {"):src.index("code_rollback() {")]
    assert 'readlink -f "$APP/current"' not in deploy_fn       # -f returned ".../current" when missing
    assert '[[ -L "$APP/current" ]]' in deploy_fn


def test_versions_consistent():
    import re as _re
    init = (ROOT / "scanner" / "__init__.py").read_text()
    pyproj = (ROOT / "pyproject.toml").read_text()
    assert _re.search(r'__version__ = "([^"]+)"', init).group(1) == _re.search(r'^version = "([^"]+)"', pyproj, _re.M).group(1)


def test_offsite_backup_script_safety():
    src = (ROOT / "deploy" / "oci" / "offsite_backup_setup.sh").read_text()
    assert "--public-access-type NoPublicAccess" in src and "NoPublicAccess ]]" in src   # private, re-checked
    assert "--access-type AnyObjectWrite" in src                                          # write-only credential
    assert 'printf \'%s\\n\' "$URL" | vm' in src                                          # URL only via stdin
    assert 'save PAR_URL' not in src and 'echo "$URL"' not in src and 'info "$URL' not in src
    assert "unset URL" in src
    assert "bucket delete" not in src and "object delete" not in src and "rm " not in src  # never deletes data
    assert r'inclusionPrefixes\":[\"db/\"]' in src                                           # retention only for V2 copies
    assert "USED < 15 * 1024 * 1048576" in src                                             # free-limit guard


def test_android_signing_script_never_prints_or_replaces_keys():
    src = (ROOT / "deploy" / "oci" / "android_signing_setup.sh").read_text()
    for bad in ('echo "$ANDROID_KEYSTORE_PASSWORD', 'info "$ANDROID_KEY', 'echo "$SP', "set -x", "--body \"$"):
        assert bad not in src
    assert "-storepass:file" in src and "gh secret set ANDROID_KEYSTORE_B64" in src      # secrets via stdin/fd
    assert "never replaces an existing key" in src and 'if [[ -f "$KS" && -f "$PW" ]]' in src
    assert "--no-overwrite" in src and "umask 077" in src
    wf = (ROOT / ".github" / "workflows" / "android.yml").read_text()
    assert "secrets.ANDROID_KEYSTORE_B64" in wf and 'rm -f "$RUNNER_TEMP/release.jks"' in wf
    assert "apksigner\" verify" in wf and "sha256sum" in wf
    nsc = (ROOT / "android" / "app" / "src" / "main" / "res" / "xml" / "network_security_config.xml").read_text()
    assert 'cleartextTrafficPermitted="false"' in nsc
