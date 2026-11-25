"""Simulate OCI Cloud Shell with a stub `oci` CLI to test the zero-cost gate of cloudshell_setup.sh.
Scenario mirrors the owner's tenancy: one old Always Free A1 VM (1 OCPU / 8 GB, 50 GB boot) in the home region."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy" / "oci" / "cloudshell_setup.sh"

OCI_STUB = r'''#!/usr/bin/env bash
args="$*"
case "$args" in
  *"region-subscription list"*"is-home-region"*) echo "ap-sydney-1" ;;
  *"region-subscription list"*) echo "ap-sydney-1" ;;
  *"structured-search"*"instance resources"*) echo '["ocid1.instance.old"]' ;;
  *"structured-search"*"bootvolume"*) echo '["ocid1.bootvolume.old"]' ;;
  *"compute instance get"*) echo '{"display-name":"nasdaq-scanner-vm","shape":"VM.Standard.A1.Flex","lifecycle-state":"RUNNING","shape-config":{"ocpus":1,"memory-in-gbs":8}}' ;;
  *"boot-volume get"*) echo 50 ;;
  *"availability-domain list"*) echo "AD-1" ;;
  *"resource-availability get"*standard-a1-core-count*) echo 3 ;;
  *"resource-availability get"*standard-a1-memory-count*) echo 16 ;;
  *"usage-api"*) echo '{"data":{"items":[{"computed-amount":0}]}}' ;;
  *) echo "UNEXPECTED oci $args" >&2; exit 9 ;;
esac
'''


def _run(tmp_path, stdin, **env):
    if not shutil.which("jq"):
        pytest.skip("jq not installed")
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    (bin_ / "oci").write_text(OCI_STUB)
    (bin_ / "gh").write_text("#!/usr/bin/env bash\nexit 0\n")
    for tool in ("ssh", "ssh-keygen"):
        if not shutil.which(tool):
            (bin_ / tool).write_text("#!/usr/bin/env bash\nexit 0\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    e = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "HOME": str(tmp_path),
         "OCI_TENANCY": "ocid1.tenancy.x", "OCI_REGION": "ap-sydney-1", **env}
    return subprocess.run(["bash", str(SCRIPT)], input=stdin, env=e, capture_output=True, text=True, timeout=60)


def test_gate_allows_1ocpu_4gb_next_to_old_vm_and_asks_before_create(tmp_path):
    p = _run(tmp_path, "FREE TIER\nno\n")
    out = p.stdout + p.stderr
    assert "nasdaq-scanner-vm" in out                                   # old VM listed, untouched
    assert "2/2 OCPU, 12/12 GB" in out.replace(".0", "")               # tenancy-wide budget respected
    assert "Will create: VCN" in out and "1 OCPU / 4 GB" in out
    assert "not approved" in out and p.returncode == 3                 # nothing created without CREATE
    assert "Month-to-date billed cost (Usage API): 0" in out


def test_gate_stops_when_exceeding_always_free(tmp_path):
    p = _run(tmp_path, "FREE TIER\n", MEM_GB="6")
    out = p.stdout + p.stderr
    assert p.returncode == 3 and "would exceed the Always Free A1 allowance" in out
    assert "Will create" not in out


def test_gate_requires_not_payg_confirmation(tmp_path):
    p = _run(tmp_path, "yes\n")
    assert p.returncode == 3 and "not approved" in p.stdout
