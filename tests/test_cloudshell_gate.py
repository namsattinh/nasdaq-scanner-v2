"""Simulate OCI Cloud Shell with stub `oci`/`ssh` to test cloudshell_setup.sh against the owner's tenancy:
existing Always Free VM `nasdaq-scanner-vm` (VM.Standard.E2.1.Micro, 1 GB, 159.13.63.133). No new VM may be created."""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy" / "oci" / "cloudshell_setup.sh"

OCI_STUB = r'''#!/usr/bin/env bash
echo "$*" >> "$HOME/oci_calls.log"
args="$*"
case "$args" in
  *"usage-api"*) echo '{"data":{"items":[{"computed-amount":0}]}}' ;;
  *"structured-search"*) echo "ocid1.instance.old" ;;
  *"compute instance get"*) echo "{\"display-name\":\"nasdaq-scanner-vm\",\"shape\":\"${STUB_SHAPE:-VM.Standard.E2.1.Micro}\",\"lifecycle-state\":\"RUNNING\",\"compartment-id\":\"c\"}" ;;
  *"list-vnics"*"public-ip"*) echo "159.13.63.133" ;;
  *"list-vnics"*"subnet-id"*) echo "ocid1.subnet.x" ;;
  *) echo "UNEXPECTED oci $args" >&2; exit 9 ;;
esac
'''


def _run(tmp_path, stdin="", **env):
    if not shutil.which("jq"):
        pytest.skip("jq not installed")
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "oci").write_text(OCI_STUB)
    (bin_ / "gh").write_text("#!/usr/bin/env bash\nexit 0\n")
    (bin_ / "ssh").write_text("#!/usr/bin/env bash\necho \"$*\" >> \"$HOME/ssh_calls.log\"; exit 255\n")
    (bin_ / "ssh-keygen").write_text('#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do [ "$1" = -f ] && { touch "$2" "$2.pub"; }; shift; done\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    e = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp_path),
         "OCI_TENANCY": "ocid1.tenancy.x", **env}
    p = subprocess.run(["bash", str(SCRIPT)], input=stdin, env=e, capture_output=True, text=True, timeout=60)
    calls = (tmp_path / "oci_calls.log").read_text() if (tmp_path / "oci_calls.log").exists() else ""
    return p, calls


def test_finds_existing_vm_and_asks_for_old_key_once(tmp_path):
    p, calls = _run(tmp_path)
    out = p.stdout + p.stderr
    assert "shape=VM.Standard.E2.1.Micro" in out and "ip=159.13.63.133" in out
    assert "Upload the old private key to Cloud Shell" in out and p.returncode == 3
    assert not re.search(r"\b(launch|terminate|delete|create|update)\b", calls), calls   # read-only so far
    assert "Month-to-date billed cost (Usage API): 0" in out


def test_refuses_unexpected_shape(tmp_path):
    p, calls = _run(tmp_path, STUB_SHAPE="VM.Standard.E4.Flex")
    assert p.returncode == 3 and "unexpected shape" in p.stdout


def test_bad_old_key_stops_without_changes(tmp_path):
    (tmp_path / "ssh-key-2026-11-22.key").write_text("not a key")
    p, calls = _run(tmp_path)
    assert p.returncode == 3 and "could not log in" in p.stdout
    assert (tmp_path / "ssh-key-2026-11-22.key").exists()          # not shredded on failure
    assert not re.search(r"\b(update|create)\b", calls)


def test_script_never_creates_or_deletes_compute():
    src = SCRIPT.read_text()
    for forbidden in ("instance launch", "instance terminate", "instance action", "compute instance delete",
                      "bv boot-volume delete", "os bucket create", "upgrade"):
        assert forbidden not in src, forbidden


def test_old_key_revoke_only_after_verified_recovery():
    src = SCRIPT.read_text()
    revoke_at = src.index("'REVOKE'")
    assert 'BASTION_OK:-}" == yes' in src[src.rindex("if [[", 0, revoke_at):revoke_at]
    # old key is shredded from Cloud Shell right after the new admin key is verified
    access = src[src.index("2/8 Secure access"):src.index("3/8 Inventory")]
    assert access.index("vm true || stop") < access.index('shred -u "$OLD"')


def test_private_keys_never_printed():
    src = SCRIPT.read_text()
    for line in src.splitlines():
        code = line.split("#", 1)[0]
        if re.search(r"\b(cat|echo|printf)\b[^|<]*(\$OLD\b|\$ADMIN_KEY\"|_rsa\"(?!\.pub))", code):
            raise AssertionError(f"private key may be printed: {line}")
    assert "set -x" not in src


def test_no_collection_without_licence():
    src = SCRIPT.read_text()
    activate = src.index('nsv2-admin activate')
    guard = src.rindex("if [[", 0, activate)
    assert 'LICENCE_DONE:-}" == yes' in src[guard:activate]


def test_resume_safe_ci_keys_and_ports():
    src = SCRIPT.read_text()
    gh = src[src.index("6/8 GitHub Actions"):src.index('VERSION="v')]
    # public keys synced to the VM before private keys go to GitHub; state saved before local keys are shredded
    assert gh.index("authorized_keys") < gh.index("gh secret set DEPLOY_SSH_KEY")
    assert gh.index("save GH_DONE yes") < gh.index("shred -u")
    assert "for p in 22 80 443" in src


def test_official_domain_and_single_approval_before_changes():
    src = SCRIPT.read_text()
    assert 'WANT_DOMAIN="${NSV2_DOMAIN:-nst-nasdaq-scanner.duckdns.org}"' in src
    assert "Enter the domain" not in src                      # never asks for the domain again
    assert "duckdns.org/update" not in src and "DUCKDNS_TOKEN" not in src   # no token needed
    assert "STOP OLD" not in src and "PREPARE" not in src
    approve = src.index('ask "Approve this first production deployment" "DEPLOY"')
    for change in ("systemctl disable --now", "security-list update", "compute instance update",
                   "setup_host.sh", "gh workflow run deploy.yml"):
        assert src.index(change) > approve, change
    assert src.count('ask "') == 2   # DEPLOY (once) + ENABLE (only after licence)


def test_v2_api_port_avoids_old_project_ports():
    root = SCRIPT.parents[2]
    unit = (root / "deploy" / "systemd" / "nsv2-api.service").read_text()
    assert "--port 8731" in unit and "8000" not in unit
    assert "127.0.0.1:8731" in (root / "deploy" / "vm" / "Caddyfile").read_text()


def test_fips_compatible_keys_only():
    """OCI Cloud Shell runs in FIPS mode where ed25519 is rejected ("ED25519 keys are not allowed in FIPS mode")."""
    src = SCRIPT.read_text()
    assert "-t ed25519" not in src
    assert src.count("ssh-keygen -q -t rsa -b 4096") == 3
