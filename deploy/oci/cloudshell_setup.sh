#!/usr/bin/env bash
# NASDAQ Scanner V2 — ONE consolidated, resumable setup from OCI Cloud Shell (browser only),
# deploying onto the EXISTING Always Free VM (VM.Standard.E2.1.Micro, 1 GB RAM). Creates NO new VM.
#
#   bash deploy/oci/cloudshell_setup.sh
#
#  1 preflight: locate the VM, verify Always Free shape, cost report (Usage API)
#  2 access: ONE-TIME use of the old SSH key you uploaded to Cloud Shell -> installs a new Cloud Shell
#    admin key (verified), then the uploaded old key file is shredded from Cloud Shell
#  3 inventory (read-only): RAM, swap, disk, OS, ports, old services; old services are only stopped with approval
#  4 network + host: open 80/443 in the subnet security list, enable Bastion plugin (recovery),
#    swap + V2 host setup in a separate namespace (never touches old project files)   [approval]
#  5 secrets (hidden input, straight to the VM) + dashboard token
#  6 GitHub secrets/variables, immutable release, deploy via GitHub Actions                [approval]
#  7 selftest, universe, Alpaca LICENCE gate, activation                                  [approval]
#  8 verification (HTTPS, 401, Verify workflow, resources, cost)
#  9 recovery: optional REAL test of an OCI Bastion managed SSH session; only after it succeeds is the
#    old Windows key offered for revocation (otherwise the old key stays as the recovery path)
set -euo pipefail

REPO="${REPO:-namsattinh/nasdaq-scanner-v2}"
VM_NAME="${VM_NAME:-nasdaq-scanner-vm}"
VM_IP_EXPECTED="${VM_IP_EXPECTED:-159.13.63.133}"
SSH_USER="${SSH_USER:-ubuntu}"
# Official dashboard domain (owner decision 2026-11-26): the existing DuckDNS name is reused, never re-created.
WANT_DOMAIN="${NSV2_DOMAIN:-nst-nasdaq-scanner.duckdns.org}"
ST_DIR="$HOME/.nasdaq-scanner-v2"; ST="$ST_DIR/state.env"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$ST_DIR"; chmod 700 "$ST_DIR"; touch "$ST"; chmod 600 "$ST"
# shellcheck disable=SC1090
source "$ST"
DOMAIN_CHANGED=""
if [[ "${DOMAIN:-}" != "$WANT_DOMAIN" ]]; then [[ -n "${DOMAIN:-}" ]] && DOMAIN_CHANGED=yes; DOMAIN="$WANT_DOMAIN"; fi

say()  { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
stop() { printf '\n\033[1;31mSTOP: %s\033[0m\n' "$*"; exit 3; }
save() { sed -i "/^$1=/d" "$ST"; printf '%s=%q\n' "$1" "$2" >> "$ST"; eval "$1=\$2"; }
ask()  { local a; read -r -p "   $1 [type '$2' to continue]: " a; [[ "$a" == "$2" ]] || stop "not approved"; }
# OCI Cloud Shell runs in FIPS mode: ed25519 keys are refused there, so every key this script creates is RSA-4096.
ADMIN_KEY="$ST_DIR/admin_rsa"
SSHO=(-o IdentitiesOnly=yes -o UserKnownHostsFile="$ST_DIR/known_hosts" -o ConnectTimeout=15 -o BatchMode=yes)
vm()   { ssh -i "$ADMIN_KEY" "${SSHO[@]}" -o StrictHostKeyChecking=yes "$SSH_USER@$VM_IP" "$@"; }

cost_report() {   # month-to-date billed amount from the Usage API (Always Free usage = 0.00)
  local start end
  start="$(date -u +%Y-%m-01T00:00:00Z)"; end="$(date -u -d "$(date -u +%Y-%m-01) +1 month" +%Y-%m-%dT00:00:00Z)"
  oci usage-api usage-summary request-summarized-usages --tenant-id "$TEN" --granularity MONTHLY \
     --time-usage-started "$start" --time-usage-ended "$end" --query-type COST 2>/dev/null \
   | jq -r '[.data.items[]?."computed-amount" // 0] | add // 0 | tostring' 2>/dev/null || echo "unavailable"
}

# ---------------------------------------------------------------- 1. preflight
say "1/8 Preflight (existing VM, no new resources)"
for c in oci jq python3 ssh ssh-keygen curl; do command -v "$c" >/dev/null || stop "missing $c (run this in OCI Cloud Shell)"; done
command -v gh >/dev/null || stop "gh CLI missing: run the bootstrap block from docs/RUNBOOK.md first"
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https --scopes repo,workflow
TEN="${OCI_TENANCY:-${TENANCY_OCID:-}}"
[[ -n "$TEN" ]] || stop "OCI_TENANCY not set (Cloud Shell normally sets it)"
COST="$(cost_report)"; info "Month-to-date billed cost (Usage API): $COST"
if [[ -z "${VM_ID:-}" ]]; then
  VM_ID="$(oci search resource structured-search --query-text \
    "query instance resources where displayName = '$VM_NAME' && lifeCycleState = 'RUNNING'" \
    --query 'data.items[0].identifier' --raw-output 2>/dev/null || true)"
  [[ -n "$VM_ID" && "$VM_ID" != null ]] || stop "running instance '$VM_NAME' not found (check Cloud Shell region = VM region)"
fi
J="$(oci compute instance get --instance-id "$VM_ID" --query data)"
SHAPE="$(jq -r .shape <<<"$J")"
VM_IP="$(oci compute instance list-vnics --instance-id "$VM_ID" --query 'data[0]."public-ip"' --raw-output)"
SUBNET="$(oci compute instance list-vnics --instance-id "$VM_ID" --query 'data[0]."subnet-id"' --raw-output)"
info "VM: $VM_NAME  shape=$SHAPE  ip=$VM_IP  state=$(jq -r '."lifecycle-state"' <<<"$J")"
[[ "$SHAPE" == "VM.Standard.E2.1.Micro" ]] || stop "unexpected shape $SHAPE (expected Always Free VM.Standard.E2.1.Micro)"
[[ "$VM_IP" == "$VM_IP_EXPECTED" ]] || stop "public IP $VM_IP != expected $VM_IP_EXPECTED (set VM_IP_EXPECTED if it changed)"
save VM_ID "$VM_ID"; save VM_IP "$VM_IP"

# ---------------------------------------------------------------- 2. access (old key used ONCE)
say "2/8 Secure access from Cloud Shell"
[[ -f "$ADMIN_KEY" ]] || ssh-keygen -q -t rsa -b 4096 -N '' -C "nsv2-cloudshell-admin" -f "$ADMIN_KEY"
if ! vm true 2>/dev/null; then
  OLD="${OLD_KEY:-}"
  if [[ -z "$OLD" ]]; then
    mapfile -t cands < <(ls -1 "$HOME"/*.key 2>/dev/null | sort -u)
    [[ ${#cands[@]} -eq 1 ]] && OLD="${cands[0]}"
  fi
  [[ -n "$OLD" && -f "$OLD" ]] || stop "Upload the old private key to Cloud Shell (gear menu > Upload: ssh-key-2026-11-22.key), then re-run.
      It is used once and then shredded from Cloud Shell. Never paste it into chat or GitHub."
  chmod 600 "$OLD"
  info "first connection to $VM_IP: host key is recorded (trust on first use from Oracle's Cloud Shell)"
  ssh -i "$OLD" "${SSHO[@]}" -o StrictHostKeyChecking=accept-new "$SSH_USER@$VM_IP" true \
    || stop "the old key could not log in as $SSH_USER@$VM_IP (wrong file or user)"
  PUB="$(cat "$ADMIN_KEY.pub")"
  ssh -i "$OLD" "${SSHO[@]}" -o StrictHostKeyChecking=yes "$SSH_USER@$VM_IP" \
    "umask 077; mkdir -p ~/.ssh; grep -qxF '$PUB' ~/.ssh/authorized_keys 2>/dev/null || echo '$PUB' >> ~/.ssh/authorized_keys"
  vm true || stop "new admin key does not work; old key kept, nothing else changed"
  info "new Cloud Shell admin key works."
  # Remember only the PUBLIC half (not secret) so the old key can be revoked later, after recovery is proven.
  save OLD_PUB "$(ssh-keygen -y -f "$OLD" | awk '{print $2}')"
  shred -u "$OLD" && info "uploaded old key shredded from Cloud Shell."
fi

# ---------------------------------------------------------------- 3. inventory (read-only)
say "3/8 Inventory of the VM (read-only)"
vm 'set -e; . /etc/os-release; echo "os=$PRETTY_NAME arch=$(uname -m) cpus=$(nproc)"; free -m | sed -n "1,3p";
    swapon --show --noheadings || true; df -Pm / | tail -1 | awk "{print \"disk_free_mb=\"\$4}";
    echo "-- listening TCP:"; sudo ss -ltnpH | awk "{print \$4, \$6}";
    echo "-- top memory processes:"; ps -eo rss=,comm= --sort=-rss | head -8 | awk "{printf \"%6d MB %s\\n\", \$1/1024, \$2}"'
OSV="$(vm '. /etc/os-release; echo "$ID $VERSION_ID $(uname -m)"')"
case "$OSV" in
  "ubuntu 20.04 x86_64"|"ubuntu 22.04 x86_64"|"ubuntu 24.04 x86_64") info "OS $OSV: covered by CI os-compat tests" ;;
  *) stop "VM OS '$OSV' is not one of the CI-tested releases (Ubuntu 20.04/22.04/24.04 x86_64)" ;;
esac
mapfile -t OLD_UNITS < <(vm 'for pid in $(sudo ss -ltnpH "( sport = :80 or sport = :443 or sport = :8731 )" | grep -o "pid=[0-9]*" | cut -d= -f2 | sort -u); do
      ps -o unit= -p "$pid"; done;
    systemctl list-units --type=service,timer --state=active --no-legend --plain | awk "{print \$1}" | grep -Ei "scanner|nasdaq|caddy|nginx|uvicorn|gunicorn|apache|httpd|certbot" || true' \
  | grep -v '^nsv2-' | grep -E '\.(service|timer)$' | sort -u || true)
info "-- old web/TLS setup (read-only):"
vm "for f in /etc/nginx/sites-enabled/* /etc/caddy/Caddyfile /etc/apache2/sites-enabled/*; do [ -f \"\$f\" ] && grep -l '$DOMAIN' \"\$f\" 2>/dev/null | sed 's/^/   config mentions domain: /'; done;
    [ -f /etc/letsencrypt/live/$DOMAIN/fullchain.pem ] && sudo openssl x509 -in /etc/letsencrypt/live/$DOMAIN/fullchain.pem -noout -enddate | sed 's/^/   certbot cert: /';
    sudo find /var/lib/caddy /root/.local/share/caddy -path '*/$DOMAIN/$DOMAIN.crt' 2>/dev/null | while read -r c; do sudo openssl x509 -in \"\$c\" -noout -enddate | sed \"s|^|   caddy cert (\$c): |\"; done; true"

# DNS: reuse the existing DuckDNS name. No token needed when it already points at the VM.
RESOLVED="$(python3 -c "import socket,sys; print(socket.gethostbyname(sys.argv[1]))" "$DOMAIN" 2>/dev/null || true)"
if [[ "$RESOLVED" == "$VM_IP" ]]; then
  info "DNS OK: $DOMAIN -> $VM_IP (no update needed)"
else
  info "WARNING: $DOMAIN resolves to '${RESOLVED:-nothing}', not $VM_IP. HTTPS will start working once it does:"
  info "         sign in at https://www.duckdns.org (browser) and set the IP of '${DOMAIN%%.*}' to $VM_IP. No token needed here."
fi

# ---------------------------------------------------------------- single consolidated approval
if [[ "${APPROVED:-}" != yes ]]; then
  say "Plan (everything below is free, reversible and keeps all old files/data)"
  info "- VM: $VM_NAME ($VM_IP), shape E2.1.Micro, unchanged (no new VM, no resize, same IP)"
  info "- security list: allow TCP 22/80/443 from the internet if missing (22 = GitHub Actions deploys, key-only)"
  info "- Oracle Cloud Agent: enable the free Bastion plugin (recovery path)"
  if [[ ${#OLD_UNITS[@]} -gt 0 && "${OLD_STOPPED:-}" != yes ]]; then
    info "- stop + disable old units occupying ports 80/443 or old scanner jobs (files/data kept, can be re-enabled):"
    printf '     %s\n' "${OLD_UNITS[@]}"
  fi
  info "- install V2 under /opt|/var/lib|/etc/nasdaq-scanner-v2 (separate users/units), 1 GiB swap if missing,"
  info "  HTTPS for https://$DOMAIN via Caddy, deploy the immutable GitHub release, live selftest"
  info "- NOT done: Alpaca data collection (licence not verified), trading, revoking the old SSH key"
  ask "Approve this first production deployment" "DEPLOY"
  save APPROVED yes
fi
if [[ ${#OLD_UNITS[@]} -gt 0 && "${OLD_STOPPED:-}" != yes ]]; then
  vm "sudo systemctl disable --now ${OLD_UNITS[*]}"
  save OLD_STOPPED_UNITS "${OLD_UNITS[*]}"
  save OLD_STOPPED yes
  info "old units stopped. To undo later: sudo systemctl enable --now ${OLD_UNITS[*]}"
fi

# ---------------------------------------------------------------- 4. network + host setup
say "4/8 Network, recovery path and V2 host setup"
SL="$(oci network subnet get --subnet-id "$SUBNET" --query 'data."security-list-ids"[0]' --raw-output)"
RULES="$(oci network security-list get --security-list-id "$SL" --query 'data."ingress-security-rules"')"
NEED=()
for p in 22 80 443; do   # 22: GitHub-hosted runners (changing IPs) deploy over key-only forced-command SSH
  jq -e --argjson p "$p" 'any(.[]; (.protocol=="6" or .protocol=="all") and (.source=="0.0.0.0/0") and
     ((."tcp-options"==null) or ((."tcp-options"."destination-port-range".min // 0) <= $p and (."tcp-options"."destination-port-range".max // 65535) >= $p)))' \
     <<<"$RULES" >/dev/null || NEED+=("$p")
done
PLUG="$(jq -c '."agent-config"."plugins-config" // []' <<<"$J")"
BASTION_ON="$(jq -r 'any(.[]; .name=="Bastion" and ."desired-state"=="ENABLED")' <<<"$PLUG")"
if [[ "${HOST_SETUP_DONE:-}" != yes ]]; then
  info "security list: opening TCP ${NEED[*]:-(nothing, already open)}"
  if [[ ${#NEED[@]} -gt 0 ]]; then
    # Keep EVERY existing rule unchanged: convert the CLI's kebab-case output to the camelCase input format.
    NEW="$(jq -c 'walk(if type == "object" then with_entries(select(.value != null)
              | .key |= (split("-") | .[0] + (.[1:] | map((.[:1] | ascii_upcase) + .[1:]) | join("")))) else . end)' <<<"$RULES")"
    for p in "${NEED[@]}"; do
      NEW="$(jq -c --argjson p "$p" '. + [{"protocol":"6","source":"0.0.0.0/0","isStateless":false,"tcpOptions":{"destinationPortRange":{"min":$p,"max":$p}}}]' <<<"$NEW")"
    done
    oci network security-list update --security-list-id "$SL" --ingress-security-rules "$NEW" --force >/dev/null
  fi
  if [[ "$BASTION_ON" != true ]]; then
    NP="$(jq -c '[.[] | {name, desiredState: ."desired-state"}] | map(select(.name != "Bastion")) + [{"name":"Bastion","desiredState":"ENABLED"}]' <<<"$PLUG")"
    oci compute instance update --instance-id "$VM_ID" --agent-config "{\"pluginsConfig\": $NP}" --force >/dev/null \
      || info "note: could not enable the Bastion plugin (recovery path); continuing"
  fi
fi
save DOMAIN "$DOMAIN"
if [[ "$DOMAIN_CHANGED" == yes && "${HOST_SETUP_DONE:-}" == yes ]]; then
  vm "echo 'SCANNER_DOMAIN=$DOMAIN' | sudo tee /etc/default/nsv2-caddy >/dev/null && sudo systemctl restart nsv2-caddy"
  gh variable set PUBLIC_URL --repo "$REPO" --body "https://$DOMAIN" 2>/dev/null || true
  info "domain switched to $DOMAIN"
fi
if [[ "${GH_DONE:-}" != yes ]]; then
  for k in deploy verify; do [[ -f "$ST_DIR/${k}_rsa" ]] || ssh-keygen -q -t rsa -b 4096 -N '' -C "nsv2-$k" -f "$ST_DIR/${k}_rsa"; done
fi
# Host scripts/units are (re)applied whenever their content in the repo changes (idempotent; keeps data,
# secrets and enabled timers). CI keys: pass "-" to keep the VM's existing forced-command keys.
HOST_HASH="$(cd "$ROOT" && cat deploy/vm/* deploy/systemd/* deploy/release/verify_archive.py .env.example | sha256sum | cut -c1-16)"
if [[ "${HOST_SETUP_DONE:-}" != yes || "${HOST_HASH_DONE:-}" != "$HOST_HASH" ]]; then
  [[ "${HOST_SETUP_DONE:-}" == yes ]] && info "host scripts changed in the repo; re-applying setup_host.sh (idempotent)"
  DPUB="-"; VPUB="-"
  [[ -f "$ST_DIR/deploy_rsa.pub" ]] && DPUB="$(cat "$ST_DIR/deploy_rsa.pub")"
  [[ -f "$ST_DIR/verify_rsa.pub" ]] && VPUB="$(cat "$ST_DIR/verify_rsa.pub")"
  tar -C "$ROOT" -czf - deploy .env.example | vm "rm -rf /tmp/scanner-setup && mkdir -p /tmp/scanner-setup && tar -xzf - -C /tmp/scanner-setup"
  vm "sudo bash /tmp/scanner-setup/deploy/vm/setup_host.sh '$DOMAIN' '$DPUB' '$VPUB'"
  save HOST_SETUP_DONE yes
  save HOST_HASH_DONE "$HOST_HASH"
fi

# ---------------------------------------------------------------- 5. secrets
say "5/8 Secrets (typed here, hidden, written only to /etc/nasdaq-scanner-v2/scanner.env on the VM)"
if [[ "${SECRETS_DONE:-}" != yes ]]; then
  info "Alpaca dashboard (browser) > API Keys. Basic (free) plan keys are enough."
  read -r -s -p "   ALPACA_KEY_ID: " AK; echo
  read -r -s -p "   ALPACA_SECRET_KEY: " AS; echo
  TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  TSHA="$(printf '%s' "$TOKEN" | sha256sum | cut -d' ' -f1)"
  sed -e "s|^ALPACA_KEY_ID=.*|ALPACA_KEY_ID=$AK|" -e "s|^ALPACA_SECRET_KEY=.*|ALPACA_SECRET_KEY=$AS|" \
      -e "s|^SCANNER_API_TOKEN_SHA256=.*|SCANNER_API_TOKEN_SHA256=$TSHA|" "$ROOT/.env.example" \
    | vm "sudo install -m 0600 -o root -g root /dev/stdin /etc/nasdaq-scanner-v2/scanner.env"
  unset AK AS
  printf '\n   \033[1;33mDASHBOARD ACCESS TOKEN (shown once; save it in your password manager now):\033[0m\n   %s\n\n' "$TOKEN"
  unset TOKEN
  read -r -p "   Press Enter after saving the token... " _
  save SECRETS_DONE yes
fi

# ---------------------------------------------------------------- 6. GitHub + release + deploy
say "6/8 GitHub Actions connectivity, release and deploy"
if [[ "${GH_DONE:-}" != yes ]]; then
  # Resume-safe: (re)create the CI keys if missing and ALWAYS sync their public halves to the VM's
  # forced-command accounts before uploading the private halves to GitHub, so they can never diverge.
  for k in deploy verify; do [[ -f "$ST_DIR/${k}_rsa" ]] || ssh-keygen -q -t rsa -b 4096 -N '' -C "nsv2-$k" -f "$ST_DIR/${k}_rsa"; done
  for k in deploy verify; do
    printf 'command="/usr/local/sbin/nsv2-%s",restrict %s\n' "$k" "$(cat "$ST_DIR/${k}_rsa.pub")" \
      | vm "sudo tee /home/nsv2${k}/.ssh/authorized_keys >/dev/null"
  done
  KNOWN="$(vm "cat /etc/ssh/ssh_host_*_key.pub" | awk -v h="$VM_IP" '{print h" "$1" "$2}')"   # pin all VM host keys
  gh secret set DEPLOY_HOST --repo "$REPO" --body "$VM_IP"
  gh secret set DEPLOY_KNOWN_HOSTS --repo "$REPO" --body "$KNOWN"
  gh secret set DEPLOY_SSH_KEY --repo "$REPO" < "$ST_DIR/deploy_rsa"
  gh secret set VERIFY_SSH_KEY --repo "$REPO" < "$ST_DIR/verify_rsa"
  gh variable set PUBLIC_URL --repo "$REPO" --body "https://$DOMAIN"
  gh variable set DEPLOY_ENABLED --repo "$REPO" --body "true"
  save GH_DONE yes   # recorded BEFORE the local copies are removed (an interruption can't desync keys)
  shred -u "$ST_DIR/deploy_rsa" "$ST_DIR/verify_rsa" 2>/dev/null || true   # private CI keys now only in GitHub
fi
VERSION="v$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/scanner/__init__.py")"
if ! gh release view "$VERSION" --repo "$REPO" >/dev/null 2>&1; then
  info "building immutable release $VERSION on GitHub Actions (tests + x86_64 wheels) ..."
  gh workflow run release.yml --repo "$REPO" --ref master -f version="$VERSION"; sleep 10
  gh run watch "$(gh run list --repo "$REPO" --workflow release.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status
fi
SHA="$(gh release download "$VERSION" --repo "$REPO" --pattern "*.sha256" --output - | cut -d' ' -f1)"
info "release $VERSION sha256 $SHA"
CUR="$(vm "readlink /opt/nasdaq-scanner-v2/current 2>/dev/null | xargs -r basename" || true)"
if [[ "$CUR" != "$VERSION" ]]; then
  if python3 - <<'PY'
from datetime import datetime, time
from zoneinfo import ZoneInfo
n = datetime.now(ZoneInfo("America/New_York"))
raise SystemExit(0 if n.weekday() < 5 and time(9, 0) <= n.time() <= time(16, 30) else 1)
PY
  then stop "US market is open (America/New_York). Deploys run outside market hours; re-run after 16:30 ET."; fi
  info "deploying $VERSION (sha256 ${SHA:0:12}...) - approved above"
  gh workflow run deploy.yml --repo "$REPO" --ref master -f action=deploy -f version="$VERSION" -f sha256="$SHA" -f confirm="I APPROVE deploy $VERSION"
  sleep 10
  gh run watch "$(gh run list --repo "$REPO" --workflow deploy.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status
fi

# ---------------------------------------------------------------- 7. validation, licence, activation
say "7/8 Live validation (delayed SIP, realtime=false), licence gate and activation"
vm "sudo nsv2-admin selftest" || stop "selftest failed (see checks above). Typical causes: wrong Alpaca keys or plan without SIP history."
if [[ "${ACTIVATED:-}" != yes ]]; then
  vm "sudo nsv2-admin universe --force"     # public Nasdaq Trader directory (not Alpaca data)
  if [[ "${LICENCE_DONE:-}" != yes ]]; then
    info "ALPACA DATA LICENCE (required before ANY Alpaca bars are stored):"
    info " 1. Alpaca dashboard > Account/Documents: open the Market Data Agreement / Terms you accepted."
    info " 2. Confirm it permits storing historical bars on your own private server for your personal,"
    info "    non-professional use, with NO redistribution (Alpaca states API data cannot be redistributed)."
    info " 3. If unclear, ask Alpaca support and re-run this script after their answer."
    read -r -p "   Type 'LICENCE OK' to confirm, or press Enter to continue WITHOUT collecting data: " a
    if [[ "$a" == "LICENCE OK" ]]; then
      read -r -p "   Where did you verify it (document/section/date)? " note
      vm "sudo nsv2-admin licence-confirm --note $(printf '%q' "${note:-owner confirmed}")"
      save LICENCE_DONE yes
    else
      vm "sudo nsv2-admin worker-enable universe && sudo systemctl enable --now nsv2-universe.timer"
      info "Licence not confirmed: ONLY the public Nasdaq symbol list is refreshed. No Alpaca data is collected or stored."
    fi
  fi
fi
if [[ "${ACTIVATED:-}" != yes && "${LICENCE_DONE:-}" == yes ]]; then
  info "Activation: universe 07:05 ET, daily 17:35 ET (first run backfills 365 days in batches of 25),"
  info "intraday every 15 min in session (top <=10), backup 19:20 ET (local). One heavy job at a time. No trading."
  ask "Approve enabling scheduled workers and starting the historical backfill" "ENABLE"
  vm "sudo nsv2-admin activate"
  save ACTIVATED yes
fi

# ---------------------------------------------------------------- 8. verification
say "8/8 Verification"
curl -fsS --max-time 20 "https://$DOMAIN/healthz" && echo || info "HTTPS not ready yet (certificate issuance can take a minute); re-run to re-check."
code="$(curl -s -o /dev/null -w '%{http_code}' "https://$DOMAIN/api/status" || true)"; info "unauthenticated /api/status -> $code (expected 401)"
gh workflow run verify.yml --repo "$REPO" --ref master && sleep 10 && \
  gh run watch "$(gh run list --repo "$REPO" --workflow verify.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status \
  || info "Verify workflow reported a problem (expected until the first daily scan completes)."
vm 'free -m | sed -n "2,3p"; systemctl is-active nsv2-api nsv2-caddy; sudo nsv2-admin health-check | head -c 1500'; echo
info "Month-to-date billed cost (Usage API, updates with a few hours delay): $(cost_report)"
# ---------------------------------------------------------------- 9. recovery path test, then optional revoke
say "9/9 Recovery path (OCI Bastion) and old key"
if [[ "${BASTION_OK:-}" != yes ]]; then
  info "If Cloud Shell's home is ever deleted, the admin key is lost. OCI Bastion (free per Oracle's FAQ) can then"
  info "open a managed SSH session. This step creates a Bastion, opens a session and logs in for real."
  read -r -p "   Type 'BASTION TEST' to run it now (recommended), or press Enter to skip: " a
  if [[ "$a" == "BASTION TEST" ]]; then
    COMP="$(jq -r '."compartment-id"' <<<"$J")"
    PRIV_IP="$(oci compute instance list-vnics --instance-id "$VM_ID" --query 'data[0]."private-ip"' --raw-output)"
    REGION="${OCI_REGION:-$(oci iam region-subscription list --tenancy-id "$TEN" --query 'data[?"is-home-region"]|[0]."region-name"' --raw-output)}"
    # Cloud Shell reaches OCI endpoints from an internal egress IP that differs from its public IP, so an
    # IP allow-list made the Bastion drop the connection (kex closed). Access still requires our private key,
    # a per-session public key and a 30-minute TTL.
    CIDR="0.0.0.0/0"
    info "waiting for the Bastion agent plugin on the VM to report RUNNING (up to 15 min) ..."
    for _ in $(seq 1 90); do
      st="$(oci instance-agent plugin get --instanceagent-id "$VM_ID" --compartment-id "$COMP" --plugin-name Bastion \
             --query 'data.status' --raw-output 2>/dev/null || true)"
      [[ "$st" == RUNNING ]] && break; sleep 10
    done
    if [[ "$st" != RUNNING ]]; then
      info "Bastion plugin not RUNNING (status: ${st:-unknown}). Recovery NOT verified; old key kept. Re-run later."
    else
      B="$(oci bastion bastion list -c "$COMP" --all --name nsv2bastion --bastion-lifecycle-state ACTIVE --query 'data[0].id' --raw-output 2>/dev/null || true)"
      if [[ -z "$B" || "$B" == null ]]; then
        oci bastion bastion create --bastion-type standard -c "$COMP" --target-subnet-id "$SUBNET" --name nsv2bastion \
          --client-cidr-list "[\"$CIDR\"]" --wait-for-state SUCCEEDED >/dev/null
        B="$(oci bastion bastion list -c "$COMP" --all --name nsv2bastion --bastion-lifecycle-state ACTIVE --query 'data[0].id' --raw-output)"
      else
        oci bastion bastion update --bastion-id "$B" --client-cidr-list "[\"$CIDR\"]" --force >/dev/null || true
      fi
      oci bastion session create-managed-ssh --bastion-id "$B" --target-resource-id "$VM_ID" --target-os-username "$SSH_USER" \
        --target-private-ip "$PRIV_IP" --ssh-public-key-file "$ADMIN_KEY.pub" --session-ttl 1800 --display-name nsv2test \
        --wait-for-state SUCCEEDED >/dev/null
      SID="$(oci bastion session list --bastion-id "$B" --all --display-name nsv2test --session-lifecycle-state ACTIVE --query 'data[0].id' --raw-output)"
      BOK=""
      for attempt in 1 2 3 4 5 6; do   # the agent needs a little time to install the session key on the VM
        if ssh -i "$ADMIN_KEY" "${SSHO[@]}" -o StrictHostKeyChecking=accept-new \
             -o ProxyCommand="ssh -i $ADMIN_KEY -o IdentitiesOnly=yes -o UserKnownHostsFile=$ST_DIR/known_hosts -o StrictHostKeyChecking=accept-new -W %h:%p -p 22 $SID@host.bastion.$REGION.oci.oraclecloud.com" \
             "$SSH_USER@$PRIV_IP" true 2>/dev/null; then BOK=yes; break; fi
        info "Bastion login attempt $attempt/6 not ready yet; retrying in 20 s ..."; sleep 20
      done
      if [[ "$BOK" == yes ]]; then
        save BASTION_OK yes; info "Bastion managed SSH session WORKS (tested). Recovery path verified."
      else
        info "Bastion session login FAILED. Recovery NOT verified; old key kept."
      fi
      oci bastion session delete --session-id "$SID" --force >/dev/null 2>&1 || true
    fi
  else
    info "Skipped: Bastion recovery NOT verified. The old Windows key stays authorised as the recovery path."
  fi
fi
if [[ "${BASTION_OK:-}" == yes && -n "${OLD_PUB:-}" && "${OLD_REVOKED:-}" != yes ]]; then
  read -r -p "   New admin key and Bastion recovery both verified. Type 'REVOKE' to remove the old Windows key from the VM, or Enter to keep it: " a
  if [[ "$a" == REVOKE ]]; then
    vm "cp ~/.ssh/authorized_keys ~/.ssh/authorized_keys.bak-nsv2 && grep -vF '$OLD_PUB' ~/.ssh/authorized_keys.bak-nsv2 > ~/.ssh/authorized_keys; chmod 600 ~/.ssh/authorized_keys"
    if vm true; then save OLD_REVOKED yes; info "old key revoked; admin login re-verified."
    else stop "unexpected: admin login failed after revoke (backup at ~/.ssh/authorized_keys.bak-nsv2; use Bastion)"; fi
  fi
fi
say "Done. Dashboard: https://$DOMAIN  (sign in with the token you saved). Data: Alpaca SIP, delayed >= 20 min, realtime=false."
