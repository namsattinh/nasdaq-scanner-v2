# Runbook — browser-only operations

Times: owner = Pacific/Auckland, market = America/New_York, technical = UTC. No Windows, local files, local SSH keys or Remote Control.

## 1. First-time setup: ONE paste in OCI Cloud Shell
Before you start, do the checks in `docs/FREE_TIER_LIMITS.md` §"Owner checks" (about 5 minutes in the browser).

Target: the EXISTING Always Free VM `nasdaq-scanner-vm` (VM.Standard.E2.1.Micro, 1 GB RAM, 159.13.63.133, Sydney). No new VM is created and nothing is terminated.

**One-time (Windows used only for this):** OCI Console → Cloud Shell → gear menu → **Upload** → select `ssh-key-2026-11-22.key`. The script uses it once to install a Cloud Shell admin key, then shreds the uploaded file. After this, Windows is no longer needed.

Open the OCI Console (Sydney region) and click the Cloud Shell icon. Paste this whole block:
```bash
( set -e; mkdir -p ~/bin; cd ~
if ! command -v gh >/dev/null; then
  V=2.103.3; A=$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')
  case $A in amd64) S=4c806978ffce1cec70853302a56d70ac6da4f19bae7adca4e1a8ab00633dd91d;; arm64) S=ee32df2323c8847f5fac6cb6b4b69ca75828e9329a8f22f677021f7b3306ce63;; esac
  curl -fsSLo gh.tgz "https://github.com/cli/cli/releases/download/v$V/gh_${V}_linux_$A.tar.gz"
  echo "$S  gh.tgz" | sha256sum -c - && tar -xzf gh.tgz && cp "gh_${V}_linux_$A/bin/gh" ~/bin/ && rm -rf gh.tgz "gh_${V}_linux_$A"
  export PATH=~/bin:$PATH; grep -q 'HOME/bin' ~/.bashrc || echo 'export PATH=$HOME/bin:$PATH' >> ~/.bashrc
fi
gh auth status >/dev/null 2>&1 || gh auth login --web --git-protocol https --scopes repo,workflow
[ -d nasdaq-scanner-v2 ] && git -C nasdaq-scanner-v2 pull -q || gh repo clone namsattinh/nasdaq-scanner-v2
bash nasdaq-scanner-v2/deploy/oci/cloudshell_setup.sh )
```
Official configuration (built into the script, never asked again): domain **nst-nasdaq-scanner.duckdns.org**, dashboard **https://nst-nasdaq-scanner.duckdns.org**, VM `nasdaq-scanner-vm`, IP 159.13.63.133, region ap-sydney-1. The script checks DNS by itself and changes nothing at DuckDNS when the name already points at the VM. No DuckDNS token is needed. V2's API listens on 127.0.0.1:8731, so it never clashes with old services. Old web servers that hold ports 80/443 are stopped and disabled, not deleted, and the undo command is printed. If the old project used Caddy, its valid certificate for the domain is copied and reused; otherwise Caddy issues a free certificate. Old certbot files stay untouched.

The script is resumable and idempotent. It only stops to ask you for:
- **GitHub browser login**: a device code you enter at github.com (first run only).
- **"DEPLOY"** (once): one approval covering everything. The full plan is listed first.
- **Alpaca keys**: typed with hidden input, written directly to the VM (first run only).
- **Dashboard token**: shown once; save it in your password manager.
- **Alpaca licence**: press **Enter** until the Market Data Agreement is verified. No Alpaca data is collected.
- **"BASTION TEST"** (recommended) and then **"REVOKE"**: offered only after a real Bastion login works.
- **"ENABLE"**: only after `LICENCE OK`.

To re-run it or continue after a stop, run `bash ~/nasdaq-scanner-v2/deploy/oci/cloudshell_setup.sh`.

## 2. Day-to-day (browser only)
- Dashboard: `https://<your-domain>` with the token.
- New release: Actions → **Release** → `vX.Y.Z`, which must match `scanner/__init__.py`. Then Actions → **Deploy** → `deploy`, the version, the SHA256 from the release, and confirm `I APPROVE deploy vX.Y.Z`. Run it outside market hours.
- Rollback: Actions → Deploy → `rollback`, the previous version, and confirm `I APPROVE rollback vX.Y.Z`. This is code only and is refused if the schema is incompatible. `rollback` switches to ANY release already installed on the VM, older or newer, so going forward again after a rollback is also `rollback <newer version>`. `deploy` of an installed version is refused because releases are immutable.
- Monitoring: Actions → **Verify production** runs twice per trading day. If a run fails, GitHub e-mails you.

## 3. Admin (Cloud Shell, admin key stored in `~/.nasdaq-scanner-v2`)
```bash
source ~/.nasdaq-scanner-v2/state.env; ssh -i ~/.nasdaq-scanner-v2/admin_rsa -o UserKnownHostsFile=~/.nasdaq-scanner-v2/known_hosts ubuntu@$VM_IP
sudo nsv2-admin status          # or: selftest | health-check | deactivate | activate | universe --force
journalctl -u nsv2-api -u 'nsv2-worker@*' --since today
```
Change a secret with `sudo nano /etc/nasdaq-scanner-v2/scanner.env`, then `sudo systemctl restart scanner-api`.
Scanner rules can be changed with the `SCAN_*` / `ELIG_*` variables in the same file (see `docs/FORMULAS.md`).

## 4. Backup and restore
- A local daily backup runs at 19:20 ET to `/var/lib/nasdaq-scanner-v2/backups`. It is a consistent snapshot with an integrity check and SHA256, and the last 7 are kept.
- **Off-VM copies (v0.4.0):** each daily backup is also uploaded to the private Always Free bucket `nsv2-backups`.
  - Upload: an HTTPS PUT through a write-only pre-authenticated request, with an MD5 check. Uploads never overwrite.
  - Retention: copies older than 30 days expire automatically. Expected size: about 1 GB of the 20 GB free.
  - A failed upload makes `health-check` and Verify fail. The local backup is still kept.
  - One-time setup, also used to renew the credential once a year. It also sets up the Android signing key (§7). Paste in OCI Cloud Shell:
    ```bash
    git -C ~/nasdaq-scanner-v2 pull -q && bash ~/nasdaq-scanner-v2/deploy/oci/offsite_backup_setup.sh; bash ~/nasdaq-scanner-v2/deploy/oci/android_signing_setup.sh
    ```
  - Restore from the bucket: OCI Console → Storage → Buckets → `nsv2-backups` → `db/` → download the `.db.gz` and its `.sha256`. Then restore it to a scratch path with `restore-check` (below). Replacing the live DB is a separate owner decision.
- Automatic restore drill (v0.2.0): right after each backup, the worker restores it into a scratch file, checks integrity, schema version and every table's row count against the snapshot, then deletes the scratch file. The result is stored in kv `backup.restore_drill`. A failed drill makes `health-check` (and so the scheduled Verify run) fail.
- Manual restore drill (scratch copy, never over the live DB): `sudo nsv2-admin restore-check <file.db.gz> <sha256> /var/lib/nasdaq-scanner-v2/restore-test.db`.

## 5. Recovery
If Cloud Shell's home directory is lost (Oracle deletes it after 6 months of inactivity), the admin key is lost with it. To recover, create a free **Bastion** managed SSH session in the Console: Bastion → Create session → Managed SSH, target `nasdaq-scanner-vm`, user `ubuntu`. Then add a new key.
If the VM itself is lost, provisioning a replacement is a separate owner decision. Deploy the same release and restore from a backup. Restoring an older DB over newer data needs an explicit owner decision.

## 6. Low-memory profile (1 GB RAM)
| Component | Limit | Measured peak at full scale (3,500 symbols, 1 year) |
|---|---|---|
| nsv2-api (uvicorn, 1 worker, ≤20 connections) | MemoryMax 160M | ~72 MB |
| nsv2-worker@* (one heavy job at a time, global lock) | MemoryMax 256M | backfill 44 MB, daily 47 MB, intraday 61 MB, backup 39 MB |
| nsv2-caddy (GOMEMLIMIT 48MiB) | MemoryMax 96M | — |
| Swap | 1 GiB file `/swapfile-nsv2`, swappiness 10 | safety net only |

CI job `memory-budget` re-measures this on every code change inside real cgroups with the same limits. OOM kills, low memory, swap > 75 % and disk < 2 GB appear in `health-check` and fail the scheduled Verify workflow.

## 7. Android app (NASDAQ Scanner)
- **First-time signing key** (once): run the Cloud Shell block in §4, which also runs `deploy/oci/android_signing_setup.sh`.
  - It creates the release key and stores it as GitHub secrets.
  - It keeps a recovery copy in `~/.nasdaq-scanner-v2/android-signing/` and in the private bucket (`keys/android-signing.tar.gz`).
  - It starts the first build. **Never delete that key**: every update must be signed with it.
- **Install on the phone**:
  1. Open https://github.com/namsattinh/nasdaq-scanner-v2/releases in the phone browser while signed in to GitHub.
  2. Open the newest `android-v…` release and tap `nasdaq-scanner-X.Y.Z.apk`.
  3. If Android asks, allow "install unknown apps" for the browser, then tap Install.
  4. Optionally, compare the SHA-256 shown in the release notes.
- **Sign in**: paste the same token you use for the web dashboard.
  - The app checks it with the server, then stores it encrypted with an Android Keystore key.
  - Sign out (Settings) removes it.
- **Update**: install the newer APK over the old one; Android keeps the data. If Android says the signature differs, the key was lost: uninstall once, then install.
- **New release** (Claude does this): Actions → Android → Run workflow → version `X.Y.Z`. It builds, verifies the signature and publishes `android-vX.Y.Z`.
- **What the app can reach**: only `https://nst-nasdaq-scanner.duckdns.org`, HTTPS only. It holds no Alpaca keys and has no trading functions.
- **After each Android release** (Claude): set `scanner/app_release.json` to the new version and release URL, then ship it with the next backend deploy. The app's update check reads it from `GET /api/app/latest`. No GitHub token is needed in the app, and the app accepts only this repository's release links.
- **Alert notifications (optional, off by default)**: Settings → Monitoring & alerts.
  - How it works: Android JobScheduler checks `/api/alerts` about every 15 min, only when online. Android may delay it in Doze or battery saver.
  - Cost: one conditional (ETag) request per check, which is negligible for the 1 GB VM.
  - It is not realtime push: the data is delayed SIP. Firebase Cloud Messaging was not used because it needs a Firebase project and an owner login. Polling gives the same result for free.
  - Severity is derived on the phone; see `docs/FORMULAS.md` → Alert severity.
  - Controls: quiet hours (NZ time), per-stock cooldown, minimum slot RVOL, watchlist only, and sound/vibration through 4 Android channels.
  - The first check only records the newest alert id, so turning it on never floods the phone with old alerts.

## Web accounts (v0.15.1)
- Create an account, or reset a forgotten password, without the access token: from Cloud Shell, SSH to the VM (see above) and run
  `read -rs -p "Password: " P; printf '%s\n' "$P" | sudo nsv2-admin account-set <username> --role admin; unset P`
  (the password is read from stdin, never from the command line; a reset signs the account out everywhere).
- `sudo nsv2-admin account-list` lists accounts (no passwords).
- In the web Settings tab (v0.15.2) any signed-in account changes its own password, and admins can set a new password for any account.
