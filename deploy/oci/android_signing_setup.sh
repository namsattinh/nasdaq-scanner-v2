#!/usr/bin/env bash
# NASDAQ Scanner Android — one-time release signing key, from OCI Cloud Shell (browser only).
#
#   bash deploy/oci/android_signing_setup.sh
#
# Idempotent. It never replaces an existing key: Android only installs updates signed with the SAME key.
#  1 creates an RSA-4096 keystore (valid ~27 years) with random passwords, unless one already exists here
#  2 stores it as GitHub repository secrets: ANDROID_KEYSTORE_B64 / _PASSWORD / ANDROID_KEY_ALIAS / ANDROID_KEY_PASSWORD
#  3 recovery copy: ~/.nasdaq-scanner-v2/android-signing/ (Cloud Shell, 0600) and, if the private bucket
#    nsv2-backups exists, the object keys/android-signing.tar.gz (never public; not subject to the db/ expiry)
#  4 starts the first signed release build (Actions -> Android, version 0.1.0) unless one exists
# Secrets go only through stdin/files; nothing secret is printed.
set -euo pipefail
REPO="${REPO:-namsattinh/nasdaq-scanner-v2}"
FIRST_VERSION="${FIRST_VERSION:-0.1.0}"
D="$HOME/.nasdaq-scanner-v2/android-signing"; KS="$D/release.jks"; PW="$D/passwords.env"
say()  { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
stop() { printf '\n\033[1;31mSTOP: %s\033[0m\n' "$*"; exit 3; }
for c in gh keytool openssl base64; do command -v "$c" >/dev/null || stop "missing $c (run this in OCI Cloud Shell)"; done
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https --scopes repo,workflow
mkdir -p "$D"; chmod 700 "$D"; umask 077

say "1/4 Signing key"
HAVE_SECRET="$(gh secret list --repo "$REPO" 2>/dev/null | awk '$1=="ANDROID_KEYSTORE_B64"{print "yes"}')"
if [[ -f "$KS" && -f "$PW" ]]; then
  info "existing keystore kept: $KS"
elif [[ "$HAVE_SECRET" == yes ]]; then
  stop "GitHub already has a signing key but this Cloud Shell has no copy. Restore keys/android-signing.tar.gz from the bucket into $D, then re-run."
else
  SP="$(openssl rand -base64 33 | tr -d '/+=\n' | cut -c1-32)"
  printf 'ANDROID_KEYSTORE_PASSWORD=%s\nANDROID_KEY_PASSWORD=%s\nANDROID_KEY_ALIAS=nsv2\n' "$SP" "$SP" > "$PW"
  # PKCS12 keystores use one password for store and key.
  keytool -genkeypair -v -keystore "$KS" -storetype PKCS12 -alias nsv2 -keyalg RSA -keysize 4096 -validity 10000 \
    -dname "CN=NASDAQ Scanner, O=Personal, C=NZ" -storepass:file <(printf '%s' "$SP") -keypass:file <(printf '%s' "$SP") >/dev/null 2>&1 \
    || stop "keytool failed"
  unset SP
  info "new keystore created"
fi
# shellcheck disable=SC1090
source "$PW"
FP="$(keytool -list -v -keystore "$KS" -storepass:file <(printf '%s' "$ANDROID_KEYSTORE_PASSWORD") -alias "$ANDROID_KEY_ALIAS" 2>/dev/null \
      | awk -F': ' '/SHA256:/{print $2; exit}')"
[[ -n "$FP" ]] || stop "cannot read the keystore (wrong password file?)"
info "certificate SHA-256: $FP"

say "2/4 GitHub secrets"
base64 -w0 "$KS" | gh secret set ANDROID_KEYSTORE_B64 --repo "$REPO" >/dev/null
printf '%s' "$ANDROID_KEYSTORE_PASSWORD" | gh secret set ANDROID_KEYSTORE_PASSWORD --repo "$REPO" >/dev/null
printf '%s' "$ANDROID_KEY_PASSWORD" | gh secret set ANDROID_KEY_PASSWORD --repo "$REPO" >/dev/null
printf '%s' "$ANDROID_KEY_ALIAS" | gh secret set ANDROID_KEY_ALIAS --repo "$REPO" >/dev/null
info "secrets set (values not shown)"

say "3/4 Recovery copy"
info "Cloud Shell copy: $D (keep it; losing the key means the app must be uninstalled and reinstalled once)"
if command -v oci >/dev/null && oci os bucket get -bn nsv2-backups >/dev/null 2>&1; then
  tar -C "$D" -czf "$D/android-signing.tar.gz" release.jks passwords.env
  if oci os object head -bn nsv2-backups --name keys/android-signing.tar.gz >/dev/null 2>&1; then
    info "bucket copy already present (kept)"
  else
    oci os object put -bn nsv2-backups --name keys/android-signing.tar.gz --file "$D/android-signing.tar.gz" --no-overwrite >/dev/null
    info "bucket copy: nsv2-backups/keys/android-signing.tar.gz (private)"
  fi
else
  info "private bucket not found: run deploy/oci/offsite_backup_setup.sh to get the off-Cloud-Shell copy"
fi

say "4/4 First signed APK"
if gh release view "android-v$FIRST_VERSION" --repo "$REPO" >/dev/null 2>&1; then
  info "android-v$FIRST_VERSION already released"
else
  gh workflow run android.yml --repo "$REPO" --ref master -f version="$FIRST_VERSION"
  info "build started (about 10 min): https://github.com/$REPO/actions/workflows/android.yml"
fi
say "Done. The APK will be at https://github.com/$REPO/releases/tag/android-v$FIRST_VERSION"
