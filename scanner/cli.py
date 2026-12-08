"""Command-line entry: ``python -m scanner.cli <command>``.

Commands used by systemd timers: universe, daily, intraday, backup.
Admin: migrate, status, worker-enable/disable, token-new, restore-check, rollback-check, calendar-check.
Secrets are never printed (except token-new, which prints a fresh token ONCE for the owner).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import secrets
import sys
from datetime import date, timedelta

from .config import get_settings
from .db import (LATEST_SCHEMA_VERSION, integrity_ok, kv_set, migrate, rollback_compatible, schema_version,
                 session, table_counts, utcnow)
from .workers import WORKERS, AlreadyRunning, WorkerDisabled, worker_run


class RedactFilter(logging.Filter):
    def __init__(self, secrets_: list[str]):
        super().__init__()
        self.secrets = [s for s in secrets_ if s]

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for s in self.secrets:
            msg = msg.replace(s, "***")
        record.msg, record.args = msg, ()
        return True


def _client(settings):
    from .alpaca import AlpacaClient
    if not settings.alpaca_key_id or not settings.alpaca_secret_key:
        raise SystemExit("Alpaca credentials not configured in environment")
    return AlpacaClient(settings.alpaca_key_id, settings.alpaca_secret_key, settings.alpaca_data_url,
                        settings.alpaca_trading_url, feed=settings.feed,
                        min_interval_s=settings.alpaca_min_interval_s)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="scanner")
    p.add_argument("--db", help="override SCANNER_DB_PATH (e.g. scratch rehearsal copy)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("status")
    for w in ("universe", "daily", "intraday", "backup"):
        sp = sub.add_parser(w)
        sp.add_argument("--force", action="store_true", help="run even if worker disabled (manual, owner only)")
        sp.add_argument("--wait-lock", type=float, default=0, metavar="SECONDS",
                        help="wait for the heavy-job lock instead of skipping; exit 75 on timeout")
    for verb in ("worker-enable", "worker-disable"):
        sp = sub.add_parser(verb)
        sp.add_argument("worker", choices=WORKERS)
    sub.add_parser("token-new")
    sp = sub.add_parser("account-set", help="create a web account, or reset its password; password read from stdin")
    sp.add_argument("username")
    sp.add_argument("--role", choices=("admin", "member"), default="admin")
    sub.add_parser("account-list", help="list web accounts (no passwords)")
    sp = sub.add_parser("licence-confirm", help="owner confirms Alpaca terms permit storing data for this personal use")
    sp.add_argument("--note", required=True, help="what was checked, e.g. 'Alpaca Market Data Agreement s.X, 2026-11-26'")
    sub.add_parser("licence-revoke")
    sp = sub.add_parser("restore-check")
    sp.add_argument("backup")
    sp.add_argument("sha256")
    sp.add_argument("target")
    sp = sub.add_parser("rollback-check")
    sp.add_argument("target_schema_version", type=int)
    sp = sub.add_parser("calendar-check")
    sp.add_argument("--days", type=int, default=400)
    sub.add_parser("schema-version")
    sub.add_parser("ideas-evaluate", help="re-evaluate Trade Ideas states now (idempotent; also runs after scans)")
    sub.add_parser("selftest", help="live checks: Alpaca SIP entitlement, Nasdaq directory, calendar (read-only)")
    sub.add_parser("health-check", help="freshness/worker/backup checks; exit 1 if unhealthy")
    sub.add_parser("seed-synthetic", help="demo/scratch only: deterministic synthetic data (feed=synthetic)")
    sp = sub.add_parser("backtest", help="Phase 5A backtest (signal evaluation + strategy); stored in backtest_runs")
    sp.add_argument("--cost-bps", type=float, default=10.0)
    sp.add_argument("--slippage-bps", type=float, default=5.0)
    sp.add_argument("--top-n", type=int, default=5)
    sp.add_argument("--hold", type=int, default=5, choices=[1, 2, 3, 5, 10, 20])
    sp.add_argument("--wait-lock", type=float, default=0, metavar="SECONDS")
    sp = sub.add_parser("evaluate", help="point-in-time evaluation of the daily candidate rule (read-only on bars)")
    sp.add_argument("--start", help="first signal session YYYY-MM-DD (default: whole history)")
    sp.add_argument("--end", help="last signal session YYYY-MM-DD")
    sp.add_argument("--wait-lock", type=float, default=0, metavar="SECONDS")
    args = p.parse_args(argv)

    s = get_settings()
    if args.db:
        import dataclasses
        s = dataclasses.replace(s, db_path=args.db)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(RedactFilter([s.alpaca_key_id, s.alpaca_secret_key, s.backup_par_url]))

    if args.cmd == "token-new":
        tok = secrets.token_urlsafe(32)
        print(json.dumps({"token": tok, "sha256": hashlib.sha256(tok.encode()).hexdigest(),
                          "note": "store sha256 in SCANNER_API_TOKEN_SHA256 on the VM; keep token in your password manager"}))
        return 0
    if args.cmd == "schema-version":
        print(LATEST_SCHEMA_VERSION)
        return 0
    if args.cmd == "restore-check":
        from .backup import restore_to_scratch
        print(json.dumps(restore_to_scratch(args.backup, args.sha256, args.target), indent=2))
        return 0

    with session(s.db_path) as conn:
        if args.cmd == "migrate":
            print(json.dumps({"applied": migrate(conn), "schema_version": schema_version(conn)}))
            return 0
        migrate(conn)
        if args.cmd in ("account-set", "account-list"):
            from . import accounts
            if args.cmd == "account-list":
                print(json.dumps(accounts.list_accounts(conn), indent=2))
                return 0
            pw = sys.stdin.readline().rstrip("\r\n")       # never on the command line (would show in ps / logs)
            try:
                res = accounts.set_account(conn, args.username, pw, args.role, "server-cli")
            except accounts.AccountError as e:
                print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
                return 2
            print(json.dumps({"ok": True, **res}, ensure_ascii=False))
            return 0
        if args.cmd == "status":
            from .api import build_status
            st = build_status(conn, s)
            st["integrity_ok"] = integrity_ok(conn)
            st["table_counts"] = table_counts(conn)
            print(json.dumps(st, indent=2, default=str))
            return 0
        if args.cmd in ("licence-confirm", "licence-revoke"):
            from .workers import LICENCE_KEY
            on = args.cmd == "licence-confirm"
            kv_set(conn, LICENCE_KEY, "true" if on else "false")
            kv_set(conn, "licence.alpaca_storage.note", (args.note if on else "revoked")[:500])
            kv_set(conn, "licence.alpaca_storage.at", utcnow().isoformat())
            print(json.dumps({"licence_confirmed": on}))
            return 0
        if args.cmd in ("worker-enable", "worker-disable"):
            kv_set(conn, f"worker.{args.worker}.enabled", "true" if args.cmd == "worker-enable" else "false")
            print(json.dumps({"worker": args.worker, "enabled": args.cmd == "worker-enable"}))
            return 0
        if args.cmd == "rollback-check":
            ok, why = rollback_compatible(schema_version(conn), args.target_schema_version)
            print(json.dumps({"compatible": ok, "reason": why}))
            return 0 if ok else 3
        if args.cmd == "selftest":
            from .health import selftest
            out = selftest(conn, _client(s), s)
            print(json.dumps(out, indent=2, default=str))
            return 0 if out["ok"] else 1
        if args.cmd == "health-check":
            from .health import health_check
            out = health_check(conn, s)
            print(json.dumps(out, indent=2, default=str))
            return 0 if out["ok"] else 1
        if args.cmd == "seed-synthetic":
            from .synthetic import seed
            print(json.dumps(seed(conn, s), default=str))
            return 0
        if args.cmd == "backtest":
            from .backtest import BacktestConfig
            from .workers import HEAVY_LOCK, load_calendar, refresh_backtest, single_instance
            cfg = BacktestConfig(cost_bps=args.cost_bps, slippage_bps=args.slippage_bps, top_n=args.top_n, hold=args.hold)
            try:
                with single_instance(s.lock_dir, HEAVY_LOCK, args.wait_lock):
                    print(json.dumps(refresh_backtest(conn, load_calendar(conn), s, force=True, cfg=cfg)))
            except AlreadyRunning as e:
                print(json.dumps({"skipped": str(e)}))
                return 75
            return 0
        if args.cmd == "evaluate":
            from datetime import date as _date
            from .workers import HEAVY_LOCK, load_calendar, single_instance
            from .evaluate import evaluate
            try:
                with single_instance(s.lock_dir, HEAVY_LOCK, args.wait_lock):
                    rep = evaluate(conn, load_calendar(conn), s,
                                   _date.fromisoformat(args.start) if args.start else None,
                                   _date.fromisoformat(args.end) if args.end else None)
            except AlreadyRunning as e:
                print(json.dumps({"skipped": str(e)}))
                return 75
            if not (args.start or args.end):
                kv_set(conn, "evaluation.latest", json.dumps(rep))   # only the full-history report is published
            print(json.dumps(rep, indent=2))
            return 0
        if args.cmd == "ideas-evaluate":
            from . import ideas_state
            print(json.dumps(ideas_state.evaluate(conn, trigger="manual"), indent=2, default=str))
            return 0
        if args.cmd == "calendar-check":
            from .workers import sync_calendar_overrides
            today = utcnow().date()
            print(json.dumps(sync_calendar_overrides(conn, _client(s), today - timedelta(days=30),
                                                     today + timedelta(days=args.days))))
            return 0
        try:
            with worker_run(conn, s, args.cmd, force=args.force, wait_seconds=args.wait_lock) as info:
                info.update(_run_worker(args.cmd, conn, s))
                print(json.dumps(info, default=str))
        except (WorkerDisabled, AlreadyRunning) as e:
            print(json.dumps({"skipped": str(e)}))
            # When the caller asked to wait (deploy's mandatory backup), a skip is a failure.
            return 75 if args.wait_lock and isinstance(e, AlreadyRunning) else 0
    return 0


def _run_worker(name: str, conn, s) -> dict:
    if name == "universe":
        from .universe import fetch_directory, parse_directory, refresh_universe
        return refresh_universe(conn, parse_directory(fetch_directory()), include_adr=s.include_adr)
    if name == "daily":
        from .workers import run_daily
        return run_daily(conn, _client(s), s)
    if name == "intraday":
        from .workers import run_intraday
        return run_intraday(conn, _client(s), s)
    if name == "backup":
        from .backup import UploadError, create_backup, record_backup, restore_drill, upload_oci, upload_par
        from .db import kv_set
        meta = create_backup(s.db_path, s.backup_dir, s.backup_keep_local)
        remote, upload_error = None, None
        if s.backup_par_url:
            try:
                remote = upload_par(meta["file"], s.backup_par_url)
            except UploadError as e:     # the local backup is still valid; health-check reports this
                upload_error = str(e)
        elif s.backup_upload_enabled and s.backup_bucket:
            remote = upload_oci(meta["file"], s.backup_bucket)
        record_backup(conn, meta, uploaded=remote is not None, remote=remote)
        kv_set(conn, "backup.offsite_error", upload_error or "")
        drill = restore_drill(meta, s.backup_dir)
        kv_set(conn, "backup.restore_drill", json.dumps(drill))
        meta.pop("counts", None)
        return {**meta, "uploaded": remote is not None, "upload_error": upload_error, "restore_drill": drill}
    raise ValueError(name)


if __name__ == "__main__":
    sys.exit(main())
