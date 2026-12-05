"""Runtime configuration from environment variables (never from committed files).

Secrets (Alpaca keys, API token hash) are read only from the process environment,
populated on the VM from /etc/nasdaq-scanner-v2/scanner.env (mode 0600, root-owned).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    v = os.environ.get(name)
    return default if v in (None, "") else float(v)


def _int(name: str, default: int) -> int:
    v = os.environ.get(name)
    return default if v in (None, "") else int(v)


@dataclass(frozen=True)
class ScannerThresholds:
    """Daily candidate filters (SCANNER_SPEC). Distinct from global eligibility.
    Every value is overridable via env (SCAN_*), defaults are the approved MVP rules."""
    price_min: float = field(default_factory=lambda: _float("SCAN_PRICE_MIN", 1.0))
    price_max: float = field(default_factory=lambda: _float("SCAN_PRICE_MAX", 100.0))
    volume_min: int = field(default_factory=lambda: _int("SCAN_VOLUME_MIN", 500_000))
    rvol_min: float = field(default_factory=lambda: _float("SCAN_RVOL_MIN", 1.5))
    abs_move_min: float = field(default_factory=lambda: _float("SCAN_ABS_MOVE_MIN", 0.03))
    avg20_volume_min: int = field(default_factory=lambda: _int("SCAN_AVG20_VOLUME_MIN", 100_000))
    baseline_sessions: int = field(default_factory=lambda: _int("SCAN_BASELINE_SESSIONS", 20))


@dataclass(frozen=True)
class Eligibility:
    """Shared global eligibility for ranking/scanner/websocket/alerts (env ELIG_*)."""
    price_min: float = field(default_factory=lambda: _float("ELIG_PRICE_MIN", 1.0))
    avg20_volume_min: int = field(default_factory=lambda: _int("ELIG_AVG20_VOLUME_MIN", 100_000))


@dataclass(frozen=True)
class Settings:
    db_path: str = field(default_factory=lambda: os.environ.get("SCANNER_DB_PATH", "data/scanner.db"))
    alpaca_key_id: str = field(default_factory=lambda: os.environ.get("ALPACA_KEY_ID", ""))
    alpaca_secret_key: str = field(default_factory=lambda: os.environ.get("ALPACA_SECRET_KEY", ""))
    alpaca_data_url: str = field(default_factory=lambda: os.environ.get("ALPACA_DATA_URL", "https://data.alpaca.markets"))
    alpaca_trading_url: str = field(default_factory=lambda: os.environ.get("ALPACA_TRADING_URL", "https://paper-api.alpaca.markets"))
    # SIP only; IEX fallback is forbidden (SCANNER_SPEC: no silent IEX fallback).
    feed: str = "sip"
    feed_delay_minutes: int = field(default_factory=lambda: _int("FEED_DELAY_MINUTES", 20))
    api_token_sha256: str = field(default_factory=lambda: os.environ.get("SCANNER_API_TOKEN_SHA256", ""))
    display_tz: str = field(default_factory=lambda: os.environ.get("DISPLAY_TZ", "Pacific/Auckland"))
    include_adr: bool = field(default_factory=lambda: _bool("INCLUDE_ADR", False))
    intraday_top_n: int = field(default_factory=lambda: min(_int("INTRADAY_TOP_N", 10), 10))
    intraday_cadence_minutes: int = field(default_factory=lambda: _int("INTRADAY_CADENCE_MINUTES", 15))
    daily_cap_days: int = 365
    # Trade classification (v0.14.0, docs/TRADE_CLASSIFICATION.md): Stage-2 trades/quotes budgets in API pages.
    flow_enabled: bool = field(default_factory=lambda: _bool("FLOW_ENABLED", True))
    flow_top_n: int = field(default_factory=lambda: _int("FLOW_TOP_N", 30))
    flow_live_pages: int = field(default_factory=lambda: _int("FLOW_LIVE_PAGES", 300))
    # Nightly budget (owner request 2026-11-30): up to 12,000 pages, time-boxed to end before the 19:20 ET backup.
    flow_daily_pages: int = field(default_factory=lambda: _int("FLOW_DAILY_PAGES", 12000))
    flow_daily_deadline_et: str = field(default_factory=lambda: os.environ.get("FLOW_DAILY_DEADLINE_ET", "19:05"))
    flow_backfill_sessions: int = field(default_factory=lambda: _int("FLOW_BACKFILL_SESSIONS", 60))
    intraday_cap_days: int = 60
    intraday_initial_days: int = 45
    overlap_days: int = 3
    mixed_batch_days: int = 35
    alpaca_min_interval_s: float = field(default_factory=lambda: _float("ALPACA_MIN_INTERVAL_S", 0.35))
    batch_size: int = field(default_factory=lambda: _int("ALPACA_BATCH_SYMBOLS", 25))
    backup_dir: str = field(default_factory=lambda: os.environ.get("SCANNER_BACKUP_DIR", "backups"))
    backup_keep_local: int = field(default_factory=lambda: _int("BACKUP_KEEP_LOCAL", 7))
    backup_bucket: str = field(default_factory=lambda: os.environ.get("BACKUP_BUCKET", ""))
    backup_upload_enabled: bool = field(default_factory=lambda: _bool("BACKUP_UPLOAD_ENABLED", False))
    # Write-only OCI pre-authenticated request URL for off-VM backups (secret; root-only env file).
    backup_par_url: str = field(default_factory=lambda: os.environ.get("BACKUP_PAR_URL", ""))
    lock_dir: str = field(default_factory=lambda: os.environ.get("SCANNER_LOCK_DIR", "data/locks"))
    thresholds: ScannerThresholds = field(default_factory=ScannerThresholds)
    eligibility: Eligibility = field(default_factory=Eligibility)
    intraday_rvol_alert: float = field(default_factory=lambda: _float("INTRADAY_RVOL_ALERT", 3.0))
    intraday_spike_alert: float = field(default_factory=lambda: _float("INTRADAY_SPIKE_ALERT", 2.0))
    # Repeat intraday_volume alerts for the same symbol within this many minutes of the last shown one are
    # stored auto-suppressed (visible with "show suppressed"); 0 disables. Never deletes or skips an alert.
    intraday_alert_cooldown_min: int = field(default_factory=lambda: _int("INTRADAY_ALERT_COOLDOWN_MIN", 30))
    intraday_slot_min_samples: int = 10
    intraday_slot_lookback_sessions: int = 20


def get_settings() -> Settings:
    return Settings()
