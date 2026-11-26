"""Consistent SQLite backups (online backup API), integrity check, SHA256, bounded
local retention, optional upload to a private OCI bucket, and restore to a scratch path.

Upload uses the OCI CLI with instance-principal auth (no keys on disk) and is
disabled unless BACKUP_UPLOAD_ENABLED=true (requires owner approval + licence check).
Restore NEVER overwrites a live database; it writes to a new path and verifies it.
"""
from __future__ import annotations

import gzip
import hashlib
import shutil
import sqlite3
import subprocess
from pathlib import Path

from .db import connect, integrity_ok, iso, schema_version, table_counts, utcnow

PREFIX = "scanner-"


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def create_backup(db_path: str, backup_dir: str, keep_local: int = 7) -> dict:
    out_dir = Path(backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    raw = out_dir / f"{PREFIX}{stamp}.db"
    src = connect(db_path)
    try:
        dst = sqlite3.connect(raw)
        try:
            src.backup(dst)  # consistent snapshot even while WAL writers are active
        finally:
            dst.close()
    finally:
        src.close()
    chk = connect(raw)
    try:
        ok = integrity_ok(chk)
        version = schema_version(chk)
        counts = table_counts(chk)
    finally:
        chk.close()
    if not ok:
        raw.unlink(missing_ok=True)
        raise RuntimeError("integrity_check failed on backup copy")
    gz = raw.with_suffix(".db.gz")
    with open(raw, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
        shutil.copyfileobj(fi, fo)
    raw.unlink()
    digest = sha256_file(gz)
    Path(str(gz) + ".sha256").write_text(f"{digest}  {gz.name}\n")
    pruned = prune_local(out_dir, keep_local)
    return {"file": str(gz), "file_name": gz.name, "sha256": digest, "size_bytes": gz.stat().st_size,
            "schema_version": version, "integrity_ok": ok, "counts": counts, "pruned": pruned,
            "created_at": iso(utcnow())}


def prune_local(out_dir: Path, keep: int) -> list[str]:
    files = sorted(out_dir.glob(f"{PREFIX}*.db.gz"))
    old = files[:-keep] if keep > 0 else []
    for f in old:
        f.unlink()
        Path(str(f) + ".sha256").unlink(missing_ok=True)
    return [f.name for f in old]


def record_backup(conn, meta: dict, uploaded: bool = False, remote: str | None = None) -> None:
    conn.execute(
        "INSERT INTO backups(created_at,file_name,sha256,size_bytes,schema_version,integrity_ok,uploaded,remote_object) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (meta["created_at"], meta["file_name"], meta["sha256"], meta["size_bytes"], meta["schema_version"],
         int(meta["integrity_ok"]), int(uploaded), remote))


def upload_oci(file_path: str, bucket: str, runner=subprocess.run) -> str:
    """Upload via OCI CLI with instance principal auth over HTTPS. Returns object name."""
    name = f"db/{Path(file_path).name}"
    for f, n in ((file_path, name), (file_path + ".sha256", name + ".sha256")):
        runner(["oci", "os", "object", "put", "--auth", "instance_principal", "--bucket-name", bucket,
                "--file", f, "--name", n, "--no-overwrite"], check=True, capture_output=True)
    return name


def restore_to_scratch(backup_gz: str, expected_sha256: str, target_path: str) -> dict:
    """Verify checksum, decompress to target (must not exist), integrity-check it."""
    target = Path(target_path)
    if target.exists():
        raise FileExistsError(f"{target} exists; restore never overwrites a database")
    actual = sha256_file(backup_gz)
    if actual != expected_sha256:
        raise ValueError("checksum mismatch")
    target.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(backup_gz, "rb") as fi, open(target, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    conn = connect(target)
    try:
        ok = integrity_ok(conn)
        return {"restored_to": str(target), "integrity_ok": ok, "schema_version": schema_version(conn),
                "counts": table_counts(conn)}
    finally:
        conn.close()


def restore_drill(meta: dict, scratch_dir: str) -> dict:
    """Automated restore drill: restore the backup just made into a scratch file, check integrity and
    that every table count matches the snapshot, then delete the scratch copy. Never touches the live DB."""
    scratch = Path(scratch_dir) / f".restore-drill-{utcnow().strftime('%Y%m%dT%H%M%SZ')}.db"
    try:
        r = restore_to_scratch(meta["file"], meta["sha256"], str(scratch))
        mismatched = sorted(t for t, n in meta.get("counts", {}).items() if r["counts"].get(t) != n)
        ok = bool(r["integrity_ok"]) and not mismatched and r["schema_version"] == meta.get("schema_version")
        return {"at": iso(utcnow()), "file_name": meta.get("file_name"), "ok": ok,
                "integrity_ok": r["integrity_ok"], "mismatched_tables": mismatched}
    except Exception as e:  # recorded, never raised: the backup itself already succeeded
        return {"at": iso(utcnow()), "file_name": meta.get("file_name"), "ok": False, "error": str(e)[:300]}
    finally:
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(scratch) + suffix).unlink(missing_ok=True)
