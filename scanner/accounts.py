"""Named web accounts (owner 2026-12-08): sign in with username + password instead of the shared access token.

- Passwords: scrypt (stdlib hashlib, no new dependency), random 16-byte salt, constant-time compare.
- Sessions: random 32-byte URL-safe token given to the browser; only its SHA-256 is stored; 30-day expiry.
- Roles: `admin` (can list / create / delete accounts) and `member` (everything else).
- Brute force: failed sign-ins are limited per username and per client address (in memory).
- The original API access token (used by the Android app) keeps working and acts as an admin, so the owner can
  sign in with it once to create the first account.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from datetime import timedelta

from .db import iso, parse_iso, transaction, utcnow

# Owner 2026-12-08: no rules for usernames or passwords beyond "not empty" (and a sane maximum length).
USERNAME_MAX = 64
PASSWORD_MIN = 1
PASSWORD_MAX = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
SESSION_DAYS = 30
ROLES = ("admin", "member")
_N, _R, _P = 2 ** 14, 8, 1            # about 16 MB and a few tens of ms per hash: fine on the 1 GB VM


class AccountError(ValueError):
    """Validation / conflict error with a user-facing message."""


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, want = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(want) // 2)
        return hmac.compare_digest(dk.hex(), want)
    except (ValueError, TypeError):
        return False


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))   # equalises timing for unknown usernames


def validate_username(username: str) -> str:
    u = (username or "").strip()
    if not u or len(u) > USERNAME_MAX or _CONTROL.search(u):
        raise AccountError("Tên đăng nhập không được để trống")
    return u


def validate_password(password: str) -> str:
    if not isinstance(password, str) or not (PASSWORD_MIN <= len(password) <= PASSWORD_MAX):
        raise AccountError("Mật khẩu không được để trống")
    return password


def _public(row: sqlite3.Row | tuple) -> dict:
    id_, username, role, created_at, created_by, last_login_at = row
    return {"id": id_, "username": username, "role": role, "created_at": created_at, "created_by": created_by,
            "last_login_at": last_login_at}


def list_accounts(conn: sqlite3.Connection) -> list[dict]:
    return [_public(r) for r in conn.execute(
        "SELECT id, username, role, created_at, created_by, last_login_at FROM accounts ORDER BY username")]


def create_account(conn: sqlite3.Connection, username: str, password: str, role: str, created_by: str) -> dict:
    u = validate_username(username)
    validate_password(password)
    if role not in ROLES:
        raise AccountError("Vai trò không hợp lệ")
    pw = hash_password(password)
    try:
        with transaction(conn):
            cur = conn.execute("INSERT INTO accounts (username, pw_hash, role, created_at, created_by) VALUES (?,?,?,?,?)",
                               (u, pw, role, iso(utcnow()), created_by))
    except sqlite3.IntegrityError:
        raise AccountError("Tên đăng nhập đã tồn tại") from None
    return _public(conn.execute("SELECT id, username, role, created_at, created_by, last_login_at FROM accounts WHERE id=?",
                                (cur.lastrowid,)).fetchone())


def set_account(conn: sqlite3.Connection, username: str, password: str, role: str, by: str) -> dict:
    """Create the account, or reset its password and role if it exists (server-side CLI, e.g. lost access token).
    The account's existing sessions are signed out on a reset."""
    u = validate_username(username)
    validate_password(password)
    if role not in ROLES:
        raise AccountError("Vai trò không hợp lệ")
    row = conn.execute("SELECT id FROM accounts WHERE username=?", (u,)).fetchone()
    if row is None:
        return {**create_account(conn, u, password, role, by), "action": "created"}
    with transaction(conn):
        conn.execute("UPDATE accounts SET pw_hash=?, role=? WHERE id=?", (hash_password(password), role, row[0]))
        conn.execute("DELETE FROM account_sessions WHERE account_id=?", (row[0],))
    return {**_public(conn.execute("SELECT id, username, role, created_at, created_by, last_login_at FROM accounts "
                                   "WHERE id=?", (row[0],)).fetchone()), "action": "password_reset"}


def delete_account(conn: sqlite3.Connection, account_id: int) -> bool:
    with transaction(conn):
        conn.execute("DELETE FROM account_sessions WHERE account_id=?", (account_id,))
        n = conn.execute("DELETE FROM accounts WHERE id=?", (account_id,)).rowcount
    return n > 0


def change_password(conn: sqlite3.Connection, account_id: int, current: str, new: str, keep_token: str | None) -> None:
    row = conn.execute("SELECT pw_hash FROM accounts WHERE id=?", (account_id,)).fetchone()
    if row is None or not verify_password(current or "", row[0]):
        raise AccountError("Mật khẩu hiện tại không đúng")
    validate_password(new)
    keep = _sha(keep_token) if keep_token else ""
    with transaction(conn):
        conn.execute("UPDATE accounts SET pw_hash=? WHERE id=?", (hash_password(new), account_id))
        # other devices are signed out; this browser stays signed in
        conn.execute("DELETE FROM account_sessions WHERE account_id=? AND token_sha256<>?", (account_id, keep))


def reset_password(conn: sqlite3.Connection, account_id: int, new: str, keep_token: str | None = None) -> bool:
    """Admin sets a new password for an account (no current password needed). That account is signed out
    everywhere, except the admin's own browser when the admin resets their own password."""
    validate_password(new)
    keep = _sha(keep_token) if keep_token else ""
    with transaction(conn):
        n = conn.execute("UPDATE accounts SET pw_hash=? WHERE id=?", (hash_password(new), account_id)).rowcount
        conn.execute("DELETE FROM account_sessions WHERE account_id=? AND token_sha256<>?", (account_id, keep))
    return n > 0


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(conn: sqlite3.Connection, username: str, password: str) -> dict | None:
    """Returns {token, username, role, expires_at} or None (same answer for unknown user and wrong password)."""
    row = conn.execute("SELECT id, username, role, pw_hash FROM accounts WHERE username=?",
                       ((username or "").strip(),)).fetchone()
    ok = verify_password(password or "", row[3] if row else _DUMMY_HASH)
    if row is None or not ok:
        return None
    token = secrets.token_urlsafe(32)
    now = utcnow()
    exp = now + timedelta(days=SESSION_DAYS)
    with transaction(conn):
        conn.execute("DELETE FROM account_sessions WHERE expires_at < ?", (iso(now),))
        conn.execute("INSERT INTO account_sessions (token_sha256, account_id, created_at, expires_at) VALUES (?,?,?,?)",
                     (_sha(token), row[0], iso(now), iso(exp)))
        conn.execute("UPDATE accounts SET last_login_at=? WHERE id=?", (iso(now), row[0]))
    return {"token": token, "username": row[1], "role": row[2], "expires_at": iso(exp)}


def resolve(conn: sqlite3.Connection, token: str | None) -> dict | None:
    """The signed-in account for a session token, or None (unknown / expired)."""
    if not token or len(token) > 200:
        return None
    row = conn.execute("SELECT a.id, a.username, a.role, s.expires_at FROM account_sessions s "
                       "JOIN accounts a ON a.id = s.account_id WHERE s.token_sha256=?", (_sha(token),)).fetchone()
    if row is None:
        return None
    exp = parse_iso(row[3])
    if exp is None or exp <= utcnow():
        return None
    return {"id": row[0], "username": row[1], "role": row[2], "kind": "account"}


def logout(conn: sqlite3.Connection, token: str) -> None:
    with transaction(conn):
        conn.execute("DELETE FROM account_sessions WHERE token_sha256=?", (_sha(token),))


class LoginLimiter:
    """Failed sign-in attempts per key within a sliding window; in memory (one API process)."""

    def __init__(self, max_failures: int, window_s: float, clock=time.monotonic):
        self.max, self.window, self.clock = max_failures, window_s, clock
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str) -> list[float]:
        now = self.clock()
        xs = [t for t in self._fails.get(key, []) if now - t < self.window]
        if xs:
            self._fails[key] = xs
        else:
            self._fails.pop(key, None)
        return xs

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key)) >= self.max

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key)
            self._fails.setdefault(key, []).append(self.clock())
            if len(self._fails) > 10_000:            # bound memory under a spray of random names
                self._fails.pop(next(iter(self._fails)))

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
