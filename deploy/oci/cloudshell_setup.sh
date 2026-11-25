#!/usr/bin/env bash
# NASDAQ Scanner V2 — ONE consolidated, resumable setup from OCI Cloud Shell (browser only).
#
#   bash deploy/oci/cloudshell_setup.sh
#
# Phases (state saved in ~/.nasdaq-scanner-v2/state.env; safe to re-run, continues where it stopped):
#   1 preflight + ZERO-COST GATE (home region, Free Tier confirmation, live A1/storage availability, existing VMs)
#   2 network + Always Free VM (1 OCPU / 6 GB A1, 50 GB boot)    [asks approval]
#   3 domain (free DuckDNS subdomain, or sslip.io fallback) + host setup (users, forced commands, Caddy HTTPS)
#   4 secrets typed here with hidden input -> written directly to the VM (never to GitHub/chat/disk here)
#   5 GitHub connectivity (repo secrets/variables via gh), release + deploy through GitHub Actions [asks approval]
#   6 selftest (Alpaca SIP, Nasdaq directory, calendar), universe load, enable workers + backfill  [asks approval]
#   7 verification (HTTPS health, 401 on data API, read-only Verify workflow)
#
# Never creates paid resources; stops with an explanation if anything is not provably within Always Free.
set -euo pipefail

REPO="${REPO:-namsattinh/nasdaq-scanner-v2}"
NAME="nasdaq-scanner-v2"
OCPUS="${OCPUS:-1}"; MEM_GB="${MEM_GB:-4}"; BOOT_GB="${BOOT_GB:-50}"
# Always Free A1 allowance for the WHOLE tenancy. Conservative default 2 OCPU / 12 GB (reported Aug-2026
# reduction). Exceeding it means trial credits are used, and when the trial ends ALL A1 VMs get disabled.
FREE_A1_OCPU="${FREE_A1_OCPU:-2}"; FREE_A1_MEM="${FREE_A1_MEM:-12}"
FREE_BLOCK_GB="${FREE_BLOCK_GB:-200}"     # Always Free block+boot total
ST_DIR="$HOME/.nasdaq-scanner-v2"; ST="$ST_DIR/state.env"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
mkdir -p "$ST_DIR"; chmod 700 "$ST_DIR"; touch "$ST"; chmod 600 "$ST"
# shellcheck disable=SC1090
source "$ST"

say()  { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
stop() { printf '\n\033[1;31mSTOP: %s\033[0m\n' "$*"; exit 3; }
save() { sed -i "/^$1=/d" "$ST"; printf '%s=%q\n' "$1" "$2" >> "$ST"; eval "$1=\$2"; }
ask()  { local a; read -r -p "   $1 [type '$2' to continue]: " a; [[ "$a" == "$2" ]] || stop "not approved"; }
ADMIN_KEY="$ST_DIR/admin_ed25519"
vm()   { ssh -i "$ADMIN_KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$ST_DIR/known_hosts" -o ConnectTimeout=10 "ubuntu@$VM_IP" "$@"; }

cost_report() {   # month-to-date billed amount from the Usage API (Always Free usage = 0.00)
  local start end
  start="$(date -u +%Y-%m-01T00:00:00Z)"; end="$(date -u -d "$(date -u +%Y-%m-01) +1 month" +%Y-%m-%dT00:00:00Z)"
  oci usage-api usage-summary request-summarized-usages --tenant-id "$TEN" --granularity MONTHLY \
     --time-usage-started "$start" --time-usage-ended "$end" --query-type COST 2>/dev/null \
   | jq -r '[.data.items[]?."computed-amount" // 0] | add // 0 | tostring' 2>/dev/null || echo "unavailable"
}

# ---------------------------------------------------------------- 1. preflight + zero-cost gate
say "1/7 Preflight and zero-cost gate"
for c in oci jq python3 ssh ssh-keygen curl; do command -v "$c" >/dev/null || stop "missing $c (run this in OCI Cloud Shell)"; done
command -v gh >/dev/null || stop "gh CLI missing: run the bootstrap block from docs/RUNBOOK.md first"
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https --scopes repo,workflow
TEN="${OCI_TENANCY:-${TENANCY_OCID:-}}"
[[ -n "$TEN" ]] || stop "OCI_TENANCY not set (Cloud Shell normally sets it)"
HOME_REGION="$(oci iam region-subscription list --tenancy-id "$TEN" --query 'data[?"is-home-region"]|[0]."region-name"' --raw-output)"
REGION="${OCI_REGION:-$(oci iam region-subscription list --tenancy-id "$TEN" --query 'data[0]."region-name"' --raw-output)}"
info "home region: $HOME_REGION   current: $REGION"
[[ "$HOME_REGION" == "$REGION" ]] || stop "Always Free compute must be created in the HOME region ($HOME_REGION). Switch Cloud Shell region."
export OCI_CLI_REGION="$REGION"

if [[ "${FREE_TIER_CONFIRMED:-}" != yes ]]; then
  info "Open: Console > Billing & Cost Management > Upgrade and Manage Payment."
  info "It must show Free Tier / Promo (trial) and NOT upgraded to Pay As You Go. Unverified = not free."
  info "This script only creates Always Free-eligible resources; it never spends trial credits on purpose."
  ask "Confirm the account is NOT Pay As You Go" "FREE TIER"
  save FREE_TIER_CONFIRMED yes
fi

info "Inventory of existing compute in the whole tenancy:"
mapfile -t INST < <(oci search resource structured-search --query-text \
  "query instance resources where lifeCycleState != 'TERMINATED' && lifeCycleState != 'TERMINATING'" \
  --query 'data.items[].identifier' --raw-output 2>/dev/null | jq -r '.[]?' || true)
USED_A1=0; USED_MEM=0; OLD_LIST=""
for id in "${INST[@]}"; do
  j="$(oci compute instance get --instance-id "$id" --query data 2>/dev/null)" || continue
  n="$(jq -r '."display-name"' <<<"$j")"; s="$(jq -r .shape <<<"$j")"; st="$(jq -r '."lifecycle-state"' <<<"$j")"
  o="$(jq -r '."shape-config".ocpus // 0' <<<"$j")"; m="$(jq -r '."shape-config"."memory-in-gbs" // 0' <<<"$j")"
  info "  - $n | $s | ${o} OCPU ${m} GB | $st"
  [[ "$n" == "$NAME-vm" ]] && { save VM_ID "$id"; continue; }
  OLD_LIST+="$n ($s, $st)\n"
  if [[ "$s" == VM.Standard.A1.Flex ]]; then USED_A1=$(python3 -c "print($USED_A1+$o)"); USED_MEM=$(python3 -c "print($USED_MEM+$m)"); fi
done
COST="$(cost_report)"; info "Month-to-date billed cost (Usage API): $COST"
case "$COST" in unavailable|0|0.0|0.00) ;; *) info "WARNING: cost is not zero. Check Console > Billing > Cost Analysis before continuing.";; esac
AD="$(oci iam availability-domain list --compartment-id "$TEN" --query 'data[0].name' --raw-output)"
avail() { oci limits resource-availability get --compartment-id "$TEN" --service-name "$1" --limit-name "$2" \
          ${3:+--availability-domain "$3"} --query 'data.available' --raw-output 2>/dev/null || echo "?"; }
if [[ -z "${VM_ID:-}" ]]; then
  CPU_AV="$(avail compute standard-a1-core-count "$AD")"; MEM_AV="$(avail compute standard-a1-memory-count "$AD")"
  info "A1 availability in $AD: OCPU=$CPU_AV, memory GB=$MEM_AV (other A1 in use: ${USED_A1} OCPU / ${USED_MEM} GB)"
  BLK_USED="$(oci search resource structured-search --query-text "query bootvolume, volume resources where lifeCycleState = 'AVAILABLE'" \
     --query 'data.items[].identifier' --raw-output 2>/dev/null | jq -r '.[]?' | while read -r v; do
       if [[ "$v" == *bootvolume* ]]; then oci bv boot-volume get --boot-volume-id "$v" --query 'data."size-in-gbs"' --raw-output
       else oci bv volume get --volume-id "$v" --query 'data."size-in-gbs"' --raw-output; fi; done | python3 -c "import sys; print(sum(int(float(x)) for x in sys.stdin.read().split() if x.replace('.','',1).isdigit()))")"
  info "Block/boot storage in use: ${BLK_USED:-0} GB of ${FREE_BLOCK_GB} GB Always Free (verify figure in docs)"
  NEED_CPU="$(python3 -c "print($USED_A1+$OCPUS)")"; NEED_MEM="$(python3 -c "print($USED_MEM+$MEM_GB)")"
  info "Always Free A1 budget (tenancy-wide): ${NEED_CPU}/${FREE_A1_OCPU} OCPU, ${NEED_MEM}/${FREE_A1_MEM} GB after this VM"
  if awk "BEGIN{exit !($NEED_CPU > $FREE_A1_OCPU || $NEED_MEM > $FREE_A1_MEM)}"; then
    printf '   Existing instances:\n%b' "$OLD_LIST"
    stop "A new ${OCPUS} OCPU/${MEM_GB} GB VM would exceed the Always Free A1 allowance (${FREE_A1_OCPU} OCPU/${FREE_A1_MEM} GB).
      Simplest safe option (your decision): in the Console, edit the OLD VM shape to 1 OCPU / 6 GB (Edit > Shape;
      reboots it, keeps its disk), or terminate it with 'Preserve boot volume' ticked (old data kept as a free
      detached disk). Then re-run this script. Nothing has been created or charged."
  fi
  if [[ "$CPU_AV" == "?" ]] || awk "BEGIN{exit !($CPU_AV < $OCPUS || $MEM_AV < $MEM_GB)}"; then
    stop "Oracle reports no A1 capacity for ${OCPUS} OCPU/${MEM_GB} GB in $AD right now. Re-run later; nothing was charged."
  fi
  (( ${BLK_USED:-0} + BOOT_GB <= FREE_BLOCK_GB )) || stop "boot volume would exceed ${FREE_BLOCK_GB} GB Always Free storage"
  if [[ -n "$OLD_LIST" ]]; then
    info "Other instances exist (listed above). They are NOT modified. A new dedicated VM is the simplest safe option."
  fi
fi

# ---------------------------------------------------------------- 2. network + VM
say "2/7 Network and Always Free VM"
if [[ -z "${VM_ID:-}" ]]; then   # approval BEFORE anything is created
  info "Will create: VCN 10.20.0.0/16, public subnet, internet gateway, security list (22,80,443),"
  info "VM.Standard.A1.Flex ${OCPUS} OCPU / ${MEM_GB} GB, ${BOOT_GB} GB boot, Ubuntu 24.04, compartment $NAME."
  ask "Approve creating these Always Free resources" "CREATE"
fi
COMP="${COMPARTMENT_OCID:-}"
if [[ -z "$COMP" ]]; then
  COMP="$(oci iam compartment list --compartment-id "$TEN" --name "$NAME" --lifecycle-state ACTIVE --query 'data[0].id' --raw-output 2>/dev/null || true)"
  if [[ -z "$COMP" || "$COMP" == null ]]; then
    COMP="$(oci iam compartment create --compartment-id "$TEN" --name "$NAME" --description "NASDAQ Scanner V2 (Always Free)" \
            --wait-for-state ACTIVE --query data.id --raw-output)"
    info "waiting 60 s for the new compartment to propagate ..."; sleep 60
  fi
fi
save COMPARTMENT_OCID "$COMP"
[[ -f "$ADMIN_KEY" ]] || ssh-keygen -q -t ed25519 -N '' -C "$NAME-admin" -f "$ADMIN_KEY"
if [[ -z "${VM_ID:-}" ]]; then
  find_id() { oci network "$1" list -c "$COMP" ${2:+--vcn-id "$2"} --display-name "$3" --query 'data[0].id' --raw-output 2>/dev/null | grep -v null || true; }
  VCN="$(find_id vcn "" "$NAME-vcn")"
  [[ -n "$VCN" ]] || VCN="$(oci network vcn create -c "$COMP" --cidr-blocks '["10.20.0.0/16"]' --display-name "$NAME-vcn" --dns-label scanner --wait-for-state AVAILABLE --query data.id --raw-output)"
  IGW="$(find_id internet-gateway "$VCN" "$NAME-igw")"
  [[ -n "$IGW" ]] || IGW="$(oci network internet-gateway create -c "$COMP" --vcn-id "$VCN" --is-enabled true --display-name "$NAME-igw" --wait-for-state AVAILABLE --query data.id --raw-output)"
  RT="$(find_id route-table "$VCN" "$NAME-rt")"
  [[ -n "$RT" ]] || RT="$(oci network route-table create -c "$COMP" --vcn-id "$VCN" --display-name "$NAME-rt" \
     --route-rules "[{\"destination\":\"0.0.0.0/0\",\"networkEntityId\":\"$IGW\"}]" --wait-for-state AVAILABLE --query data.id --raw-output)"
  SL="$(find_id security-list "$VCN" "$NAME-sl")"
  [[ -n "$SL" ]] || SL="$(oci network security-list create -c "$COMP" --vcn-id "$VCN" --display-name "$NAME-sl" \
     --egress-security-rules '[{"protocol":"all","destination":"0.0.0.0/0"}]' \
     --ingress-security-rules '[{"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":22,"max":22}}},{"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":80,"max":80}}},{"protocol":"6","source":"0.0.0.0/0","tcpOptions":{"destinationPortRange":{"min":443,"max":443}}}]' \
     --wait-for-state AVAILABLE --query data.id --raw-output)"
  SUB="$(find_id subnet "$VCN" "$NAME-subnet")"
  [[ -n "$SUB" ]] || SUB="$(oci network subnet create -c "$COMP" --vcn-id "$VCN" --cidr-block 10.20.1.0/24 --display-name "$NAME-subnet" \
     --dns-label app --route-table-id "$RT" --security-list-ids "[\"$SL\"]" --wait-for-state AVAILABLE --query data.id --raw-output)"
  IMG="$(oci compute image list -c "$COMP" --operating-system "Canonical Ubuntu" --operating-system-version "24.04" \
     --shape VM.Standard.A1.Flex --sort-by TIMECREATED --sort-order DESC --query 'data[0].id' --raw-output)"
  for ad in $(oci iam availability-domain list --compartment-id "$TEN" --query 'data[].name' --raw-output | jq -r '.[]'); do
    info "launching in $ad ..."
    if VM_ID="$(oci compute instance launch -c "$COMP" --availability-domain "$ad" --shape VM.Standard.A1.Flex \
         --shape-config "{\"ocpus\":$OCPUS,\"memoryInGBs\":$MEM_GB}" --boot-volume-size-in-gbs "$BOOT_GB" \
         --image-id "$IMG" --subnet-id "$SUB" --assign-public-ip true --display-name "$NAME-vm" \
         --metadata "{\"ssh_authorized_keys\":\"$(cat "$ADMIN_KEY.pub")\"}" \
         --wait-for-state RUNNING --query data.id --raw-output 2>"$ST_DIR/launch.err")"; then
      save VM_ID "$VM_ID"; break
    fi
    grep -qi "capacity" "$ST_DIR/launch.err" && { info "out of host capacity in $ad"; continue; }
    cat "$ST_DIR/launch.err"; stop "instance launch failed"
  done
  [[ -n "${VM_ID:-}" ]] || stop "Oracle has no free A1 capacity right now in any AD. Re-run later (nothing was charged)."
fi
VM_IP="$(oci compute instance list-vnics --instance-id "$VM_ID" --query 'data[0]."public-ip"' --raw-output)"
save VM_IP "$VM_IP"; info "VM: $VM_ID  public IP: $VM_IP"
info "waiting for SSH ..."
for _ in $(seq 1 60); do
  ssh -i "$ADMIN_KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$ST_DIR/known_hosts" \
      -o ConnectTimeout=5 -o BatchMode=yes "ubuntu@$VM_IP" true 2>/dev/null && break; sleep 10
done
vm true || stop "cannot reach VM over SSH yet; re-run in a few minutes"

# ---------------------------------------------------------------- 3. domain + host setup
say "3/7 Domain, HTTPS and host hardening"
if [[ -z "${DOMAIN:-}" ]]; then
  info "Recommended (free, on the Public Suffix List): sign in at https://www.duckdns.org in your browser,"
  info "create a subdomain and set its IP to: $VM_IP"
  read -r -p "   Enter the domain (e.g. myscanner.duckdns.org) or leave empty for ${VM_IP//./-}.sslip.io (less reliable TLS): " d
  save DOMAIN "${d:-${VM_IP//./-}.sslip.io}"
fi
for _ in $(seq 1 30); do
  [[ "$(python3 -c "import socket,sys; print(socket.gethostbyname(sys.argv[1]))" "$DOMAIN" 2>/dev/null)" == "$VM_IP" ]] && break
  info "waiting for $DOMAIN to resolve to $VM_IP ..."; sleep 10
done
for k in deploy verify; do [[ -f "$ST_DIR/${k}_ed25519" ]] || ssh-keygen -q -t ed25519 -N '' -C "$NAME-$k" -f "$ST_DIR/${k}_ed25519"; done
if [[ "${HOST_SETUP_DONE:-}" != yes ]]; then
  tar -C "$ROOT" -czf - deploy .env.example | vm "rm -rf /tmp/scanner-setup && mkdir -p /tmp/scanner-setup && tar -xzf - -C /tmp/scanner-setup"
  vm "sudo bash /tmp/scanner-setup/deploy/vm/setup_host.sh '$DOMAIN' '$(cat "$ST_DIR/deploy_ed25519.pub")' '$(cat "$ST_DIR/verify_ed25519.pub")'"
  save HOST_SETUP_DONE yes
fi

# ---------------------------------------------------------------- 4. secrets (hidden input, straight to VM)
say "4/7 Secrets (typed here, hidden, written only to /etc/nasdaq-scanner/scanner.env on the VM)"
if [[ "${SECRETS_DONE:-}" != yes ]]; then
  info "Alpaca dashboard (browser) > Paper or Live account > API Keys. Basic (free) plan keys are enough."
  read -r -s -p "   ALPACA_KEY_ID: " AK; echo
  read -r -s -p "   ALPACA_SECRET_KEY: " AS; echo
  TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  TSHA="$(printf '%s' "$TOKEN" | sha256sum | cut -d' ' -f1)"
  { sed -e "s|^ALPACA_KEY_ID=.*|ALPACA_KEY_ID=$AK|" -e "s|^ALPACA_SECRET_KEY=.*|ALPACA_SECRET_KEY=$AS|" \
        -e "s|^SCANNER_API_TOKEN_SHA256=.*|SCANNER_API_TOKEN_SHA256=$TSHA|" "$ROOT/.env.example"; } \
    | vm "sudo install -m 0600 -o root -g root /dev/stdin /etc/nasdaq-scanner/scanner.env"
  unset AK AS
  printf '\n   \033[1;33mDASHBOARD ACCESS TOKEN (shown once; save it in your password manager now):\033[0m\n   %s\n\n' "$TOKEN"
  unset TOKEN
  read -r -p "   Press Enter after saving the token... " _
  save SECRETS_DONE yes
fi

# ---------------------------------------------------------------- 5. GitHub connectivity + release + deploy
say "5/7 GitHub Actions connectivity, release and deploy"
KNOWN="$(vm "cat /etc/ssh/ssh_host_ed25519_key.pub" | awk -v h="$VM_IP" '{print h" "$1" "$2}')"
gh secret set DEPLOY_HOST --repo "$REPO" --body "$VM_IP"
gh secret set DEPLOY_KNOWN_HOSTS --repo "$REPO" --body "$KNOWN"
gh secret set DEPLOY_SSH_KEY --repo "$REPO" < "$ST_DIR/deploy_ed25519"
gh secret set VERIFY_SSH_KEY --repo "$REPO" < "$ST_DIR/verify_ed25519"
gh variable set PUBLIC_URL --repo "$REPO" --body "https://$DOMAIN"
gh variable set DEPLOY_ENABLED --repo "$REPO" --body "true"
shred -u "$ST_DIR/deploy_ed25519" "$ST_DIR/verify_ed25519" 2>/dev/null || true   # private CI keys now only in GitHub secrets
VERSION="v$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/scanner/__init__.py")"
if ! gh release view "$VERSION" --repo "$REPO" >/dev/null 2>&1; then
  info "building immutable release $VERSION ..."
  gh workflow run release.yml --repo "$REPO" --ref master -f version="$VERSION"; sleep 8
  gh run watch "$(gh run list --repo "$REPO" --workflow release.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status
fi
SHA="$(gh release download "$VERSION" --repo "$REPO" --pattern "*.sha256" --output - | cut -d' ' -f1)"
info "release $VERSION sha256 $SHA"
CUR="$(vm "readlink /opt/nasdaq-scanner/current 2>/dev/null | xargs -r basename" || true)"
if [[ "$CUR" != "$VERSION" ]]; then
  if python3 - <<'PY'
from datetime import datetime, time
from zoneinfo import ZoneInfo
n = datetime.now(ZoneInfo("America/New_York"))
raise SystemExit(0 if n.weekday() < 5 and time(9, 0) <= n.time() <= time(16, 30) else 1)
PY
  then stop "US market is open (America/New_York). Deploys run outside market hours; re-run this script after 16:30 ET."; fi
  ask "Approve production deploy of $VERSION (sha256 ${SHA:0:12}...)" "DEPLOY"
  gh workflow run deploy.yml --repo "$REPO" --ref master -f action=deploy -f version="$VERSION" -f sha256="$SHA" -f confirm="I APPROVE deploy $VERSION"
  sleep 8
  gh run watch "$(gh run list --repo "$REPO" --workflow deploy.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status
fi

# ---------------------------------------------------------------- 6. live validation + activation
say "6/7 Live validation (delayed SIP, realtime=false) and activation"
vm "sudo scanner-admin selftest" || stop "selftest failed (see checks above). Typical causes: wrong Alpaca keys or plan without SIP history."
if [[ "${ACTIVATED:-}" != yes ]]; then
  vm "sudo scanner-admin universe --force"     # public Nasdaq Trader directory (not Alpaca data)
  if [[ "${LICENCE_DONE:-}" != yes ]]; then
    info "ALPACA DATA LICENCE (required before ANY Alpaca bars are stored):"
    info " 1. Alpaca dashboard > Account/Documents: open the Market Data Agreement / Terms you accepted."
    info " 2. Confirm it permits storing historical bars on your own private server for your personal,"
    info "    non-professional use, with NO redistribution (Alpaca states API data cannot be redistributed)."
    info " 3. If unclear, ask Alpaca support and re-run this script after their answer."
    read -r -p "   Type 'LICENCE OK' to confirm, or press Enter to stop here without collecting data: " a
    if [[ "$a" != "LICENCE OK" ]]; then
      vm "sudo scanner-admin worker-enable universe && sudo systemctl enable --now scanner-universe.timer"
      say "Stopped before data collection (licence not confirmed). App is deployed; re-run later to continue."
      exit 0
    fi
    read -r -p "   Where did you verify it (document/section/date)? " note
    vm "sudo scanner-admin licence-confirm --note $(printf '%q' "${note:-owner confirmed}")"
    save LICENCE_DONE yes
  fi
  info "Activation enables: universe (07:05 ET), daily (17:35 ET, first run backfills 365 days),"
  info "intraday (every 15 min in session, top <=10), backup (19:20 ET, local only). No trading."
  ask "Approve enabling scheduled workers and starting the historical backfill" "ENABLE"
  vm "sudo scanner-admin activate"
  save ACTIVATED yes
fi

# ---------------------------------------------------------------- 7. verification
say "7/7 Verification"
curl -fsS --max-time 20 "https://$DOMAIN/healthz" && echo || info "HTTPS not ready yet (certificate issuance can take a minute); re-run to re-check."
code="$(curl -s -o /dev/null -w '%{http_code}' "https://$DOMAIN/api/status" || true)"; info "unauthenticated /api/status -> $code (expected 401)"
gh workflow run verify.yml --repo "$REPO" --ref master && sleep 8 && \
  gh run watch "$(gh run list --repo "$REPO" --workflow verify.yml --limit 1 --json databaseId -q '.[0].databaseId')" --repo "$REPO" --exit-status \
  || info "Verify workflow reported a problem (expected until the first daily scan completes)."
vm "sudo scanner-admin status" | head -c 3000; echo
info "Month-to-date billed cost (Usage API, updates with a few hours delay): $(cost_report)"
info "Keep the OLD VM until you have used the new dashboard successfully; this script never deletes anything."
say "Done. Dashboard: https://$DOMAIN  (sign in with the token you saved). Data: Alpaca SIP, delayed >= 20 min, realtime=false."
