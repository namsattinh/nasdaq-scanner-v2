#!/usr/bin/env bash
# CI-only: runs INSIDE an ubuntu:<version> container started with --memory=1g --memory-swap=1g.
# Proves the release (uv-managed Python 3.12 + bundled x86_64 wheels) installs offline and runs on that
# Ubuntu release, and that the full-scale synthetic workload fits in 1 GB without OOM.
#   /src = repository (read-only), /dist = built release
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
# Ubuntu mirrors are sometimes mid-sync ("File has unexpected size"): retry, and fail loudly if curl is still missing.
for i in 1 2 3 4 5; do
  if apt-get update -q -o Acquire::Retries=3 >/dev/null && \
     apt-get install -y -q --no-install-recommends curl ca-certificates >/dev/null; then break; fi
  echo "apt attempt $i failed (mirror sync?), retrying in $((i * 15)) s"; sleep $((i * 15))
done
command -v curl >/dev/null || { echo "curl could not be installed (Ubuntu mirror problem)"; exit 1; }
. /etc/os-release; echo "OS: $PRETTY_NAME  glibc: $(ldd --version | head -1 | awk '{print $NF}')"
UV_VER=0.13.9; UVS=a7fbaff2b9a271d85c1bdb540941090fd1ce011797b4abeb48e4dcd39c2471d5
curl -fsSLo /tmp/uv.tgz "https://github.com/astral-sh/uv/releases/download/$UV_VER/uv-x86_64-unknown-linux-gnu.tar.gz"
echo "$UVS  /tmp/uv.tgz" | sha256sum -c - >/dev/null
tar -xzf /tmp/uv.tgz -C /tmp
UV_PYTHON_INSTALL_DIR=/opt/py /tmp/uv-x86_64-unknown-linux-gnu/uv python install 3.12 --quiet
PY="$(UV_PYTHON_INSTALL_DIR=/opt/py /tmp/uv-x86_64-unknown-linux-gnu/uv python find 3.12)"
REL=$(ls /dist/nasdaq-scanner-v*.tar.gz | head -1); NAME=$(basename "$REL" .tar.gz)
"$PY" /src/deploy/release/verify_archive.py "$REL" "$(cut -d' ' -f1 "$REL.sha256")" "$NAME"
mkdir -p /app && tar --no-same-owner -xzf "$REL" -C /app && cd "/app/$NAME"
"$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --no-index --find-links wheels --no-deps --require-hashes -r requirements.txt
echo "offline install OK ($("$PY" --version))"
export SCANNER_DB_PATH=/tmp/s.db SCANNER_LOCK_DIR=/tmp/locks SCANNER_BACKUP_DIR=/tmp/bk
.venv/bin/python -m scanner.cli seed-synthetic >/dev/null
.venv/bin/python -m scanner.cli backup --force >/dev/null
MB_RC=0
MEMBENCH_ROOT="/app/$NAME" .venv/bin/python /src/scripts/membench.py --workdir /tmp/mb --symbols 3500 > /tmp/mb.json || MB_RC=$?
echo "membench exit code: $MB_RC"; cat /tmp/mb.json
PEAK=$(( $(cat /sys/fs/cgroup/memory.peak 2>/dev/null || echo 0) / 1048576 ))
OOM=$(awk '/^oom_kill /{print $2}' /sys/fs/cgroup/memory.events 2>/dev/null || echo 0)
"$PY" - "$PEAK" "$OOM" <<'PY'
import json, sys
rows = json.load(open("/tmp/mb.json"))
print("container peak MB:", sys.argv[1], "oom_kill:", sys.argv[2])
for r in rows:
    print(f"  {r['phase']:9s} peak {r.get('peak_rss_mb')} MB  {r['status']}")
bad = [r for r in rows if r["status"] != "ok"]
sys.exit(1 if bad else 0)
PY
[[ "$OOM" == 0 ]] || { echo "OOM kills: $OOM"; exit 1; }
echo "COMPAT OK on $PRETTY_NAME"
