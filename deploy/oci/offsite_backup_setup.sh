#!/usr/bin/env bash
# NASDAQ Scanner V2 — off-VM backups to a PRIVATE OCI Object Storage bucket (Always Free), from OCI Cloud Shell.
#
#   bash deploy/oci/offsite_backup_setup.sh
#
# Resumable and idempotent. It needs the Cloud Shell admin key created by cloudshell_setup.sh.
# What it does:
#  1 preflight: the existing VM, the V2 release on it (>= v0.4.0), month-to-date cost, Object Storage usage
#  2 bucket nsv2-backups: private (no public access), Standard tier, created only if missing
#  3 retention: lifecycle rule deletes ONLY this bucket's db/ backup copies older than 30 days. This needs
#    one IAM policy letting the Object Storage service apply lifecycle rules in this compartment.
#  4 write-only pre-authenticated request (PAR, 365 days): the VM can upload, but cannot read, list or delete.
#    The PAR URL goes straight to the VM's root-only env file over SSH stdin; it is never printed or saved here.
#  5 test: one backup now, uploaded with an MD5 check, then confirmed in the bucket; health-check on the VM.
# Nothing old is deleted. No VM, IP or shape change. Expected use: ~33 MB/day x 30 days = ~1 GB of the
# 20 GB Always Free Object Storage.
set -euo pipefail

BUCKET="${BUCKET:-nsv2-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
PAR_DAYS="${PAR_DAYS:-365}"
MIN_RELEASE="0.4.0"
ST_DIR="$HOME/.nasdaq-scanner-v2"; ST="$ST_DIR/state.env"
say()  { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
stop() { printf '\n\033[1;31mSTOP: %s\033[0m\n' "$*"; exit 3; }
[[ -f "$ST" && -f "$ST_DIR/admin_rsa" ]] || stop "run deploy/oci/cloudshell_setup.sh first (admin key/state not found)"
# shellcheck disable=SC1090
source "$ST"
save() { sed -i "/^$1=/d" "$ST"; printf '%s=%q\n' "$1" "$2" >> "$ST"; eval "$1=\$2"; }
SSHO=(-o IdentitiesOnly=yes -o UserKnownHostsFile="$ST_DIR/known_hosts" -o ConnectTimeout=15 -o BatchMode=yes)
vm() { ssh -i "$ST_DIR/admin_rsa" "${SSHO[@]}" -o StrictHostKeyChecking=yes "${SSH_USER:-ubuntu}@$VM_IP" "$@"; }

# ------------------------------------------------------------------ 1. preflight
say "1/5 Preflight"
for c in oci jq ssh; do command -v "$c" >/dev/null || stop "missing $c (run this in OCI Cloud Shell)"; done
TEN="${OCI_TENANCY:-${TENANCY_OCID:-}}"; [[ -n "$TEN" ]] || stop "OCI_TENANCY not set"
[[ -n "${VM_ID:-}" && -n "${VM_IP:-}" ]] || stop "VM not recorded in $ST (run cloudshell_setup.sh first)"
COMP="$(oci compute instance get --instance-id "$VM_ID" --query 'data."compartment-id"' --raw-output)"
REGION="${OCI_REGION:-$(oci compute instance get --instance-id "$VM_ID" --query 'data.region' --raw-output)}"
case "$REGION" in syd|SYD) REGION=ap-sydney-1 ;; esac
vm true || stop "cannot reach the VM with the Cloud Shell admin key"
REL="$(vm 'basename "$(readlink /opt/nasdaq-scanner-v2/current)"')"
info "VM $VM_IP release $REL, region $REGION"
[[ "$(printf '%s\n%s\n' "$MIN_RELEASE" "${REL#v}" | sort -V | head -1)" == "$MIN_RELEASE" ]] \
  || stop "the VM runs $REL; off-VM backups need >= v$MIN_RELEASE (deploy it via GitHub Actions first)"
# Usage of ALL buckets in this compartment vs the 20 GB Always Free allowance (stop well before it).
USED=0
while read -r b; do
  [[ -n "$b" ]] || continue
  s="$(oci os bucket get -bn "$b" --fields approximateSize --query 'data."approximate-size"' --raw-output 2>/dev/null || echo 0)"
  USED=$(( USED + ${s:-0} ))
done < <(oci os bucket list -c "$COMP" --all --query 'data[].name' --raw-output 2>/dev/null | jq -r '.[]?' 2>/dev/null || true)
info "Object Storage used in this compartment: $(( USED / 1048576 )) MB (Always Free: 20 GB)"
(( USED < 15 * 1024 * 1048576 )) || stop "more than 15 GB already used; not adding backups (free limit is 20 GB)"
COST="$(oci usage-api usage-summary request-summarized-usages --tenant-id "$TEN" --granularity MONTHLY \
  --time-usage-started "$(date -u +%Y-%m-01T00:00:00Z)" \
  --time-usage-ended "$(date -u -d "$(date -u +%Y-%m-01) +1 month" +%Y-%m-%dT00:00:00Z)" --query-type COST 2>/dev/null \
  | jq -r '[.data.items[]?."computed-amount" // 0] | add // 0 | tostring' 2>/dev/null || echo unavailable)"
info "Month-to-date billed cost: $COST"

# ------------------------------------------------------------------ 2. bucket
say "2/5 Private bucket '$BUCKET'"
if oci os bucket get -bn "$BUCKET" >/dev/null 2>&1; then
  info "exists (kept as is)"
else
  oci os bucket create -c "$COMP" --name "$BUCKET" --public-access-type NoPublicAccess --storage-tier Standard \
    --versioning Disabled >/dev/null
  info "created (private, Standard tier)"
fi
[[ "$(oci os bucket get -bn "$BUCKET" --query 'data."public-access-type"' --raw-output)" == NoPublicAccess ]] \
  || stop "bucket $BUCKET is not private; refusing to upload"

# ------------------------------------------------------------------ 3. retention
say "3/5 Retention: delete backup copies older than $RETENTION_DAYS days (only db/ in $BUCKET)"
PNAME="nsv2-objectstorage-lifecycle"
if [[ "$COMP" == "$TEN" ]]; then WHERE="tenancy"; else WHERE="compartment id $COMP"; fi
if [[ -z "$(oci iam policy list -c "$COMP" --all --name "$PNAME" --query 'data[0].id' --raw-output 2>/dev/null | grep -v null || true)" ]]; then
  oci iam policy create -c "$COMP" --name "$PNAME" \
    --description "Lets Object Storage apply lifecycle rules (NASDAQ Scanner V2 backup retention)" \
    --statements "[\"Allow service objectstorage-$REGION to manage object-family in $WHERE\"]" >/dev/null
  info "IAM policy $PNAME created (free)"
fi
RULE="[{\"name\":\"nsv2-expire-db-backups\",\"action\":\"DELETE\",\"timeAmount\":$RETENTION_DAYS,\"timeUnit\":\"DAYS\",\"isEnabled\":true,\"objectNameFilter\":{\"inclusionPrefixes\":[\"db/\"]}}]"
ok=""
for _ in 1 2 3 4 5 6 7 8 9; do   # the new IAM policy can take a minute to apply
  if oci os object-lifecycle-policy put -bn "$BUCKET" --items "$RULE" --force >/dev/null 2>&1; then ok=yes; break; fi
  sleep 20
done
[[ -n "$ok" ]] && info "lifecycle rule set" || info "WARNING: lifecycle rule not set yet (IAM still applying). Re-run later; backups still work."

# ------------------------------------------------------------------ 4. write-only PAR -> VM
say "4/5 Write-only upload credential for the VM"
now=$(date -u +%s)
if [[ -n "${PAR_NAME:-}" && "${PAR_EXPIRES_EPOCH:-0}" -gt $(( now + 60*86400 )) ]] \
   && vm 'sudo grep -q "^BACKUP_PAR_URL=https://" /etc/nasdaq-scanner-v2/scanner.env'; then
  info "existing credential $PAR_NAME is valid until $(date -u -d "@$PAR_EXPIRES_EPOCH" +%F); kept"
else
  name="nsv2-backup-write-$(date -u +%Y%m%d%H%M)"
  exp="$(date -u -d "+$PAR_DAYS days" +%Y-%m-%dT%H:%M:%SZ)"
  J="$(oci os preauth-request create -bn "$BUCKET" --name "$name" --access-type AnyObjectWrite --time-expires "$exp")"
  URL="$(jq -r '.data."full-path" // empty' <<<"$J")"
  [[ -n "$URL" ]] || URL="https://objectstorage.$REGION.oraclecloud.com$(jq -r '.data."access-uri"' <<<"$J")"
  # stdin only: the URL never appears in a command line, a log or this terminal
  printf '%s\n' "$URL" | vm 'sudo bash -c '\''read -r u; f=/etc/nasdaq-scanner-v2/scanner.env; umask 077
    grep -v "^BACKUP_PAR_URL=" "$f" > "$f.new"; printf "BACKUP_PAR_URL=%s\n" "$u" >> "$f.new"
    chown root:root "$f.new"; chmod 0600 "$f.new"; mv "$f.new" "$f"'\'''
  unset URL J
  save PAR_NAME "$name"; save PAR_EXPIRES_EPOCH "$(date -u -d "$exp" +%s)"
  info "credential $name installed on the VM (expires $exp; re-run this script before then to renew)"
  # Revoke older write credentials of this bucket (credentials only; no backup data is touched).
  oci os preauth-request list -bn "$BUCKET" --all --query 'data[].{id:id,name:name}' 2>/dev/null \
    | jq -r --arg keep "$name" '.[]? | select(.name|startswith("nsv2-backup-write-")) | select(.name!=$keep) | .id' \
    | while read -r id; do oci os preauth-request delete -bn "$BUCKET" --par-id "$id" --force >/dev/null && info "revoked old credential"; done
fi

# ------------------------------------------------------------------ 5. test
say "5/5 Test: one backup now, uploaded off-VM"
OUT="$( (vm 'sudo nsv2-admin backup --force --wait-lock 1800' || true) | tail -1)"
UP="$(jq -r '.uploaded // false' <<<"$OUT" 2>/dev/null || echo false)"
FILE="$(jq -r '.file_name // empty' <<<"$OUT" 2>/dev/null || true)"
SIZE="$(jq -r '.size_bytes // 0' <<<"$OUT" 2>/dev/null || echo 0)"
if [[ "$UP" != true || -z "$FILE" ]]; then
  info "backup result: $(jq -c '{file_name, uploaded, upload_error, restore_drill}' <<<"$OUT" 2>/dev/null || echo "$OUT")"
  stop "upload did not succeed (local backup is fine). Re-run this script; if it repeats, tell Claude the line above."
fi
REMOTE_SIZE="$(oci os object head -bn "$BUCKET" --name "db/$FILE" 2>/dev/null | jq -r '."content-length" // 0' || echo 0)"
[[ "$REMOTE_SIZE" == "$SIZE" ]] || stop "object db/$FILE in the bucket has size '$REMOTE_SIZE', expected $SIZE"
info "OK: db/$FILE ($(( SIZE / 1048576 )) MB) is in the private bucket; size matches; MD5 was checked by OCI on upload"
vm 'sudo nsv2-admin health-check' | jq -c '{ok, problems}' || true
save OFFSITE_DONE yes
say "Done. Daily backups (19:20 ET) are now also copied off-VM; copies older than $RETENTION_DAYS days expire automatically."
info "Restore later: OCI Console -> Storage -> Buckets -> $BUCKET -> db/ -> download, or ask Claude (docs/RUNBOOK.md §4)."
