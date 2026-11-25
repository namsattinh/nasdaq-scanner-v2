#!/usr/bin/env bash
# CI-only end-to-end rehearsal of the production VM on a GitHub-hosted Ubuntu runner (systemd + sudo).
# Runs the REAL setup_host.sh, deploys real releases over SSH through the forced commands, rolls back,
# checks HTTPS through Caddy, runs workers via systemd units, and runs the full-scale memory benchmark
# INSIDE nsv2.slice (MemoryMax 600M for all of V2 = what is left after OS/SSH on the 1 GB VM).
# Synthetic data only. Never run this on the production VM.
set -euo pipefail
[[ "${CI:-}" == "true" ]] || { echo "CI only"; exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
W="$(mktemp -d)"; chmod 700 "$W"
SUM="${GITHUB_STEP_SUMMARY:-/dev/null}"
pass() { echo "PASS: $*"; echo "- ✅ $*" >> "$SUM"; }
fail() { echo "FAIL: $*"; echo "- ❌ $*" >> "$SUM"; exit 1; }
echo "### VM end-to-end rehearsal (1 GB profile)" >> "$SUM"

# --- releases (built exactly like the Release workflow) ---
for v in v0.0.1 v0.0.2; do bash deploy/release/build_release.sh "$v" >/dev/null; done
SHA1=$(cut -d' ' -f1 dist/nasdaq-scanner-v0.0.1.tar.gz.sha256); SHA2=$(cut -d' ' -f1 dist/nasdaq-scanner-v0.0.2.tar.gz.sha256)

# --- CI identities (private keys never printed) ---
ssh-keygen -q -t ed25519 -N '' -C ci-deploy -f "$W/deploy"
ssh-keygen -q -t ed25519 -N '' -C ci-verify -f "$W/verify"

# --- host setup exactly as in production (domain localhost -> Caddy internal CA) ---
sudo bash deploy/vm/setup_host.sh localhost "$(cat "$W/deploy.pub")" "$(cat "$W/verify.pub")"
pass "setup_host.sh completed (users, uv Python 3.12, Caddy, sudoers, forced commands, units, slice)"
TOKEN="ci-$(openssl rand -hex 16)"
TSHA=$(printf '%s' "$TOKEN" | sha256sum | cut -d' ' -f1)
sudo sed -i "s|^SCANNER_API_TOKEN_SHA256=.*|SCANNER_API_TOKEN_SHA256=$TSHA|" /etc/nasdaq-scanner-v2/scanner.env
sudo touch /etc/nasdaq-scanner-v2/allow-market-hours-deploy   # CI only: deploy at any time of day

# --- sshd + pinned host key ---
command -v sshd >/dev/null || sudo apt-get install -y -q openssh-server >/dev/null
sudo systemctl start ssh 2>/dev/null || sudo systemctl start sshd
ssh-keyscan -t ed25519 localhost 2>/dev/null > "$W/known_hosts"
S="ssh -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile=$W/known_hosts -o BatchMode=yes"

# --- deploy v0.0.1 over SSH via forced command ---
$S -i "$W/deploy" nsv2deploy@localhost "deploy v0.0.1 $SHA1" < dist/nasdaq-scanner-v0.0.1.tar.gz
pass "deploy v0.0.1 over SSH forced command"
if $S -i "$W/deploy" nsv2deploy@localhost id 2>/dev/null; then fail "deploy identity ran an arbitrary command"; fi
if $S -i "$W/verify" nsv2verify@localhost "cat /etc/passwd" 2>/dev/null; then fail "verify identity ran an arbitrary command"; fi
$S -i "$W/verify" nsv2verify@localhost health | grep -q '"ok"' || fail "verify health"
pass "arbitrary commands denied for both identities; read-only health OK"

# --- synthetic data, second deploy (backup + migration rehearsal), rollback ---
sudo nsv2-admin seed-synthetic >/dev/null
$S -i "$W/deploy" nsv2deploy@localhost "deploy v0.0.2 $SHA2" < dist/nasdaq-scanner-v0.0.2.tar.gz
sudo sh -c "ls /var/lib/nasdaq-scanner-v2/backups/*.db.gz" >/dev/null || fail "no pre-deploy backup"
pass "deploy v0.0.2 with pre-deploy backup and migration rehearsal"
$S -i "$W/deploy" nsv2deploy@localhost "rollback v0.0.1" >/dev/null
[[ "$(basename "$(readlink /opt/nasdaq-scanner-v2/current)")" == v0.0.1 ]] || fail "rollback target"
curl -fsS http://127.0.0.1:8731/healthz >/dev/null || fail "health after rollback"
pass "rollback to v0.0.1, data kept: $(sudo nsv2-admin status | python3 -c 'import json,sys; print(json.load(sys.stdin)["counts"])')"
$S -i "$W/deploy" nsv2deploy@localhost "rollback v0.0.2" >/dev/null

# --- HTTPS via Caddy, auth ---
curl -fsSk https://localhost/healthz | grep -q ok || fail "https health via Caddy"
[[ "$(curl -sk -o /dev/null -w '%{http_code}' https://localhost/api/status)" == 401 ]] || fail "unauthenticated api not 401"
curl -fsSk -H "Authorization: Bearer $TOKEN" https://localhost/api/status | grep -q '"realtime": *false' || fail "authenticated status"
pass "HTTPS via Caddy: /healthz ok, /api/status 401 without token, 200 with token, realtime=false"

# --- workers through real systemd units ---
sudo nsv2-admin worker-enable backup >/dev/null
sudo systemctl start nsv2-worker@backup.service
pass "backup worker unit succeeded"
sudo nsv2-admin worker-enable daily >/dev/null
sudo systemctl start nsv2-worker@daily.service
sudo journalctl -u nsv2-worker@daily.service --no-pager | grep -q "licence not confirmed" || fail "licence gate"
pass "daily worker blocked by Alpaca licence gate (no data collected)"

# --- full-scale memory benchmark INSIDE nsv2.slice while API + Caddy serve traffic ---
sudo install -d -o nsv2 -g nsv2 /var/lib/nasdaq-scanner-v2/mb
sudo install -m 0644 scripts/membench.py /var/lib/nasdaq-scanner-v2/membench.py
( for _ in $(seq 1 400); do curl -sk -o /dev/null -H "Authorization: Bearer $TOKEN" https://localhost/api/status;
    curl -sk -o /dev/null -H "Authorization: Bearer $TOKEN" "https://localhost/api/candidates?include_eligible=true"; sleep 0.2; done ) &
LOAD=$!
CUR=/opt/nasdaq-scanner-v2/current
sudo env MEMBENCH_ROOT="$CUR" GITHUB_STEP_SUMMARY=/dev/null "$CUR/.venv/bin/python" /var/lib/nasdaq-scanner-v2/membench.py \
  --workdir /var/lib/nasdaq-scanner-v2/mb --symbols 3500 \
  --wrap "systemd-run --quiet --wait --pipe --collect --slice=nsv2.slice -p MemoryMax={limit} --uid=nsv2 --gid=nsv2 -p WorkingDirectory=/var/lib/nasdaq-scanner-v2 -E MEMBENCH_ROOT=$CUR --" \
  | tee "$W/membench.json" || fail "membench"
wait "$LOAD" || true
CG=/sys/fs/cgroup/nsv2.slice
PEAK_MB=$(( $(cat "$CG/memory.peak") / 1048576 ))
OOM=$(awk '/^oom_kill /{print $2}' "$CG/memory.events")
API_MB=$(( $(systemctl show -P MemoryPeak nsv2-api.service) / 1048576 ))
CADDY_MB=$(( $(systemctl show -P MemoryPeak nsv2-caddy.service) / 1048576 ))
{
  echo ""
  echo "| metric | value |"; echo "|---|---|"
  echo "| nsv2.slice peak (all V2: API + Caddy + workers + benchmark) | ${PEAK_MB} MB of 600 MB cap |"
  echo "| nsv2-api peak | ${API_MB} MB |"; echo "| nsv2-caddy peak | ${CADDY_MB} MB |"
  echo "| OOM kills in nsv2.slice | ${OOM} |"
  echo "| left for OS + SSH on a 1 GB VM | $((1024 - PEAK_MB)) MB |"
} >> "$SUM"
[[ "$OOM" == 0 ]] || fail "OOM kills: $OOM"
(( PEAK_MB < 600 )) || fail "slice peak ${PEAK_MB} MB"
pass "no OOM; V2 peak ${PEAK_MB} MB -> $((1024 - PEAK_MB)) MB left for OS/SSH on 1 GB"

# --- no private key material anywhere in logs or installed files ---
# Look for the ACTUAL secrets of this run (base64 body lines of the generated private keys, and the
# dashboard token) instead of the marker text, which legitimately appears in source code
# (e.g. verify_archive.py and SSL libraries in the venv).
NEEDLES="$W/needles"
for k in "$W/deploy" "$W/verify"; do sed -n '2p;3p' "$k"; done > "$NEEDLES"
echo "$TOKEN" >> "$NEEDLES"
sudo journalctl -b --no-pager | tee "$W/journal.txt" >/dev/null
if grep -qFf "$NEEDLES" "$W/journal.txt"; then fail "secret material in journal"; fi
if sudo grep -rqFf "$NEEDLES" /opt/nasdaq-scanner-v2 /var/lib/nasdaq-scanner-v2 /var/lib/nsv2-deploy /etc/nsv2-caddy 2>/dev/null; then
  fail "secret material in installed files"; fi
# Any real PEM private key block (marker line followed by base64) in releases/data is also refused.
if sudo grep -rIzlP -- '-----BEGIN [A-Z ]*PRIVATE KEY-----\n[A-Za-z0-9+/=]{40,}' /opt/nasdaq-scanner-v2/releases /var/lib/nasdaq-scanner-v2 2>/dev/null | grep -q .; then
  fail "PEM private key block in files"; fi
pass "no private key material or token in journal, releases or data directory"
rm -rf "$W"
