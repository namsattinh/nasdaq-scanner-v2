#!/usr/bin/env python3
"""Verify a release tarball before extraction (stdlib only; runs on the VM with system python3).

Checks: expected SHA256, a single top-level prefix directory, only regular files and
directories (no symlinks, hardlinks, devices, FIFOs), no absolute paths or '..', no
setuid/setgid bits, size limits, and that no forbidden files (DBs, keys, .env) are present.
Exit code 0 = OK; non-zero = reject.
"""
from __future__ import annotations

import hashlib
import posixpath
import sys
import tarfile

MAX_MEMBERS = 2000
MAX_TOTAL_BYTES = 50 * 1024 * 1024
FORBIDDEN_SUFFIXES = (".db", ".sqlite", ".sqlite3", ".pem", ".key", ".env", ".p12", ".pfx")
FORBIDDEN_NAMES = {".env", "id_rsa", "id_ed25519", "scanner.env"}
# Built at runtime so this file itself does not contain the literal markers.
SECRET_MARKERS = tuple(f"-----BEGIN {k}PRIVATE KEY-----".encode() for k in ("", "RSA ", "EC ", "OPENSSH ", "DSA "))


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path: str, expected_sha256: str | None = None, expected_prefix: str | None = None) -> list[str]:
    errors: list[str] = []
    if expected_sha256 is not None and sha256(path) != expected_sha256.lower():
        return ["sha256 mismatch"]
    total = 0
    prefixes = set()
    with tarfile.open(path, "r:gz") as tf:
        members = tf.getmembers()
        if len(members) > MAX_MEMBERS:
            errors.append("too many members")
        for m in members:
            name = m.name
            norm = posixpath.normpath(name)
            if name.startswith("/") or norm.startswith("..") or "/../" in f"/{name}/" or "\\" in name:
                errors.append(f"unsafe path: {name!r}")
                continue
            if not (m.isfile() or m.isdir()):
                errors.append(f"non-regular member (link/device): {name!r}")
            if m.mode & 0o6000:
                errors.append(f"setuid/setgid: {name!r}")
            base = posixpath.basename(norm)
            if base in FORBIDDEN_NAMES or base.endswith(FORBIDDEN_SUFFIXES):
                errors.append(f"forbidden file: {name!r}")
            prefixes.add(norm.split("/", 1)[0])
            total += m.size
            if m.isfile() and m.size < 5 * 1024 * 1024 and not name.endswith(".whl"):
                data = tf.extractfile(m).read()
                if any(marker in data for marker in SECRET_MARKERS):
                    errors.append(f"private key material in: {name!r}")
        if total > MAX_TOTAL_BYTES:
            errors.append("archive too large")
    if len(prefixes) != 1:
        errors.append(f"expected one top-level directory, got {sorted(prefixes)[:5]}")
    elif expected_prefix and prefixes != {expected_prefix}:
        errors.append(f"unexpected prefix {prefixes}")
    return errors


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: verify_archive.py <tar.gz> [sha256] [prefix]", file=sys.stderr)
        return 2
    errs = verify(argv[1], argv[2] if len(argv) > 2 and argv[2] != "-" else None, argv[3] if len(argv) > 3 else None)
    for e in errs:
        print(f"REJECT: {e}", file=sys.stderr)
    if not errs:
        print("archive OK")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
