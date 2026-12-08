import dataclasses
import hashlib

import pytest
from fastapi.testclient import TestClient

from scanner import accounts
from scanner.api import create_app
from tests.conftest import seed_symbols

TOKEN = "test-token-not-a-secret"
H = {"Authorization": f"Bearer {TOKEN}"}
PW = "correct horse battery"


@pytest.fixture
def client(settings, conn):
    s = dataclasses.replace(settings, api_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest())
    seed_symbols(conn, ["AAA"])
    return TestClient(create_app(s))


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


def make(client, username="alice", password=PW, role="member", headers=H):
    return client.post("/api/accounts", json={"username": username, "password": password, "role": role}, headers=headers)


def login(client, username="alice", password=PW):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def test_password_hash_roundtrip_and_salted():
    h1, h2 = accounts.hash_password(PW), accounts.hash_password(PW)
    assert h1 != h2 and h1.startswith("scrypt$") and PW not in h1
    assert accounts.verify_password(PW, h1) and not accounts.verify_password("wrong password!", h1)
    assert not accounts.verify_password(PW, "garbage")


def test_access_token_is_admin_and_creates_first_account(client, conn):
    assert client.get("/api/auth/me", headers=H).json() == {"username": "access-token", "role": "admin", "kind": "token"}
    r = make(client, role="admin")
    assert r.status_code == 201 and r.json()["username"] == "alice" and "pw_hash" not in r.json()
    raw = conn.execute("SELECT pw_hash FROM accounts").fetchone()[0]
    assert PW not in raw
    lst = client.get("/api/accounts", headers=H).json()["accounts"]
    assert [a["username"] for a in lst] == ["alice"] and all("pw_hash" not in a for a in lst)


def test_login_session_reaches_data_and_logout_revokes(client, conn):
    make(client)
    r = login(client)
    assert r.status_code == 200
    tok = r.json()["token"]
    assert r.json()["role"] == "member"
    assert client.get("/api/market", headers=bearer(tok)).status_code == 200
    assert client.get("/api/auth/me", headers=bearer(tok)).json()["username"] == "alice"
    stored = conn.execute("SELECT token_sha256 FROM account_sessions").fetchone()[0]
    assert stored != tok and len(stored) == 64                     # only the hash is stored
    assert client.post("/api/auth/logout", headers=bearer(tok)).status_code == 200
    assert client.get("/api/market", headers=bearer(tok)).status_code == 401


def test_wrong_password_unknown_user_same_answer_and_rate_limit(client):
    make(client)
    a = login(client, password="wrong password!!")
    b = login(client, username="nobody", password="wrong password!!")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    for _ in range(4):
        login(client, password="wrong password!!")
    assert login(client).status_code == 429                         # 5 failures: blocked even with the right one


def test_members_cannot_manage_accounts(client):
    make(client)
    tok = login(client).json()["token"]
    assert client.get("/api/accounts", headers=bearer(tok)).status_code == 403
    assert make(client, "bob", headers=bearer(tok)).status_code == 403


def test_admin_account_manages_but_cannot_delete_itself(client):
    make(client, "boss", role="admin")
    tok = login(client, "boss").json()["token"]
    assert make(client, "bob", headers=bearer(tok)).status_code == 201
    accts = {a["username"]: a["id"] for a in client.get("/api/accounts", headers=bearer(tok)).json()["accounts"]}
    assert client.delete(f"/api/accounts/{accts['boss']}", headers=bearer(tok)).status_code == 400
    bob = login(client, "bob").json()["token"]
    assert client.delete(f"/api/accounts/{accts['bob']}", headers=bearer(tok)).status_code == 200
    assert client.get("/api/market", headers=bearer(bob)).status_code == 401   # deleting signs the account out
    assert login(client, "bob").status_code == 401


def test_no_username_or_password_rules_except_not_empty(client):
    """Owner 2026-12-08: no length / character rules."""
    assert make(client, "a", password="1").status_code == 201
    assert make(client, "Anh Bộ Đội", password="x").status_code == 201
    assert make(client, "   ").status_code in (400, 422)
    assert client.post("/api/accounts", json={"username": "b", "password": "", "role": "member"}, headers=H).status_code in (400, 422)
    assert make(client, "A").status_code == 400                      # usernames are case-insensitive: "a" exists
    assert login(client, "a", "1").status_code == 200


def test_change_password_keeps_this_session_and_signs_out_others(client):
    make(client)
    t1, t2 = login(client).json()["token"], login(client).json()["token"]
    bad = client.post("/api/auth/password", json={"current": "nope nope nope", "new": "another password 1"}, headers=bearer(t1))
    assert bad.status_code == 400
    ok = client.post("/api/auth/password", json={"current": PW, "new": "another password 1"}, headers=bearer(t1))
    assert ok.status_code == 200
    assert client.get("/api/market", headers=bearer(t1)).status_code == 200
    assert client.get("/api/market", headers=bearer(t2)).status_code == 401
    assert login(client).status_code == 401 and login(client, password="another password 1").status_code == 200


def test_limiter_window():
    now = [0.0]
    lim = accounts.LoginLimiter(2, 10, clock=lambda: now[0])
    lim.fail("k"); lim.fail("k")
    assert lim.blocked("k")
    now[0] = 11
    assert not lim.blocked("k")


def test_dashboard_only_at_root(client):
    """Owner 2026-12-08: the /nasdaq path was removed again; the dashboard lives at / only."""
    assert client.get("/").status_code == 200
    assert client.get("/nasdaq").status_code == 404


def test_cli_account_set_creates_and_resets_password_from_stdin(settings, conn, monkeypatch, capsys):
    import io
    import json as _json
    from scanner import cli
    monkeypatch.setattr("sys.stdin", io.StringIO("example-pass-1\n"))
    assert cli.main(["--db", str(settings.db_path), "account-set", "admin", "--role", "admin"]) == 0
    out = _json.loads(capsys.readouterr().out)
    assert out["ok"] and out["action"] == "created" and out["role"] == "admin" and "example-pass" not in _json.dumps(out)
    row = conn.execute("SELECT pw_hash, role FROM accounts WHERE username='admin'").fetchone()
    assert accounts.verify_password("example-pass-1", row[0]) and row[1] == "admin"
    monkeypatch.setattr("sys.stdin", io.StringIO("new-pass\n"))
    assert cli.main(["--db", str(settings.db_path), "account-set", "admin"]) == 0
    assert _json.loads(capsys.readouterr().out)["action"] == "password_reset"
    row = conn.execute("SELECT pw_hash FROM accounts WHERE username='admin'").fetchone()
    assert accounts.verify_password("new-pass", row[0])
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))
    assert cli.main(["--db", str(settings.db_path), "account-set", "admin"]) == 2     # empty password refused


def test_admin_resets_another_accounts_password_and_signs_it_out(client):
    make(client, "boss", role="admin")
    make(client, "bob")
    boss = login(client, "boss").json()["token"]
    bob = login(client, "bob").json()["token"]
    ids = {a["username"]: a["id"] for a in client.get("/api/accounts", headers=bearer(boss)).json()["accounts"]}
    # members cannot reset passwords
    assert client.post(f"/api/accounts/{ids['boss']}/password", json={"password": "x"}, headers=bearer(bob)).status_code == 403
    assert client.post(f"/api/accounts/{ids['bob']}/password", json={"password": "new-bob"}, headers=bearer(boss)).status_code == 200
    assert client.get("/api/market", headers=bearer(bob)).status_code == 401
    assert login(client, "bob").status_code == 401 and login(client, "bob", "new-bob").status_code == 200
    # an admin resetting their own password stays signed in on this browser
    assert client.post(f"/api/accounts/{ids['boss']}/password", json={"password": "new-boss"}, headers=bearer(boss)).status_code == 200
    assert client.get("/api/market", headers=bearer(boss)).status_code == 200
    assert login(client, "boss", "new-boss").status_code == 200
    assert client.post("/api/accounts/9999/password", json={"password": "x"}, headers=H).status_code == 404
    assert client.post(f"/api/accounts/{ids['bob']}/password", json={"password": ""}, headers=H).status_code in (400, 422)
