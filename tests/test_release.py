import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy" / "release"))
import verify_archive  # noqa: E402


def _tar(path, members):
    with tarfile.open(path, "w:gz") as tf:
        for name, kind in members:
            ti = tarfile.TarInfo(name)
            if kind == "file":
                data = b"x"
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
            elif kind == "dir":
                ti.type = tarfile.DIRTYPE
                tf.addfile(ti)
            elif kind == "symlink":
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
            elif kind == "hardlink":
                ti.type = tarfile.LNKTYPE
                ti.linkname = "p/a"
                tf.addfile(ti)
            elif kind == "suid":
                ti.mode = 0o4755
                ti.size = 1
                tf.addfile(ti, io.BytesIO(b"x"))
    return str(path)


def test_ok_archive(tmp_path):
    p = _tar(tmp_path / "a.tar.gz", [("p", "dir"), ("p/a", "file")])
    assert verify_archive.verify(p, expected_prefix="p") == []
    sha = verify_archive.sha256(p)
    assert verify_archive.verify(p, sha) == []
    assert verify_archive.verify(p, "0" * 64) == ["sha256 mismatch"]


@pytest.mark.parametrize("members", [
    [("p/../../etc/x", "file")],
    [("/abs", "file")],
    [("p/a", "file"), ("p/l", "symlink")],
    [("p/a", "file"), ("p/h", "hardlink")],
    [("p/s", "suid")],
    [("p/scanner.db", "file")],
    [("p/.env", "file")],
    [("p/a", "file"), ("q/b", "file")],
])
def test_rejects_unsafe(tmp_path, members):
    p = _tar(tmp_path / "b.tar.gz", members)
    assert verify_archive.verify(p) != []


def test_build_release_reproducible(tmp_path):
    if subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True).returncode != 0:
        pytest.skip("no git history")
    a = subprocess.run(["bash", "deploy/release/build_release.sh", "v0.0.0"], cwd=ROOT, capture_output=True, text=True)
    assert a.returncode == 0, a.stderr
    b = subprocess.run(["bash", "deploy/release/build_release.sh", "v0.0.0"], cwd=ROOT, capture_output=True, text=True)
    assert a.stdout.strip().splitlines()[-1] == b.stdout.strip().splitlines()[-1]
    for f in (ROOT / "dist").glob("nasdaq-scanner-v0.0.0*"):
        f.unlink()


def test_rejects_private_key_content(tmp_path):
    p = tmp_path / "k.tar.gz"
    with tarfile.open(p, "w:gz") as tf:
        data = ("-----BEGIN " + "OPENSSH PRIVATE KEY-----\nabc\n").encode()
        ti = tarfile.TarInfo("p/notes.txt")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    assert any("private key" in e for e in verify_archive.verify(str(p)))
