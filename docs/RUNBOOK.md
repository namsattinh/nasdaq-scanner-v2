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
The script (`deploy/oci/cloudshell_setup.sh`) is resumable. It only stops to ask you for:
- **GitHub browser login**: a device code you enter at github.com.
- **"REVOKE"** (optional): removes the old Windows key from the VM after the new Cloud Shell key works.
- **"STOP OLD"**: only if old-project services occupy ports 80/443/8000. They are stopped and disabled, not deleted.
- **"PREPARE"**: opens 80/443 in the security list, enables the free Bastion plugin (recovery), adds 1 GiB swap, and installs V2 under separate `nsv2` users and paths.
- **Domain**: create a free DuckDNS subdomain in your browser and point it at the IP shown. Leave it empty to use sslip.io, which is less reliable.
- **Alpaca keys**: typed with hidden input and written directly to the VM.
- **Dashboard token**: shown once; save it in your password manager.
- **"DEPLOY"**: runs outside US market hours.
- **Alpaca licence**: type `LICENCE OK` only after checking Alpaca's Market Data Agreement; press Enter to stop safely before any data is stored.
- **"ENABLE"**: turns on the workers and starts the backfill.

To re-run it or continue after a stop, run `bash ~/nasdaq-scanner-v2/deploy/oci/cloudshell_setup.sh`.

## 2. Day-to-day (browser only)
- Dashboard: `https://<your-domain>` with the token.
- New release: Actions → **Release** → `vX.Y.Z`, which must match `scanner/__init__.py`. Then Actions → **Deploy** → `deploy`, the version, the SHA256 from the release, and confirm `I APPROVE deploy vX.Y.Z`. Run it outside market hours.
- Rollback: Actions → Deploy → `rollback`, the previous version, and confirm `I APPROVE rollback vX.Y.Z`. This is code only and is refused if the schema is incompatible.
- Monitoring: Actions → **Verify production** runs twice per trading day. If a run fails, GitHub e-mails you.

## 3. Admin (Cloud Shell, admin key stored in `~/.nasdaq-scanner-v2`)
```bash
source ~/.nasdaq-scanner-v2/state.env; ssh -i ~/.nasdaq-scanner-v2/admin_ed25519 -o UserKnownHostsFile=~/.nasdaq-scanner-v2/known_hosts ubuntu@$VM_IP
sudo nsv2-admin status          # or: selftest | health-check | deactivate | activate | universe --force
journalctl -u nsv2-api -u 'nsv2-worker@*' --since today
```
Change a secret with `sudo nano /etc/nasdaq-scanner-v2/scanner.env`, then `sudo systemctl restart scanner-api`.
Scanner rules can be changed with the `SCAN_*` / `ELIG_*` variables in the same file (see `docs/FORMULAS.md`).

## 4. Backup and restore
- A local daily backup runs at 19:20 ET to `/var/lib/nasdaq-scanner-v2/backups`. It is a consistent snapshot with an integrity check and SHA256, and the last 7 are kept.
- Off-VM upload to Object Storage is **off** until you check the Alpaca licence and approve (`BACKUP_UPLOAD_ENABLED`, `BACKUP_BUCKET`).
- Restore drill (scratch copy, never over the live DB): `sudo nsv2-admin restore-check <file.db.gz> <sha256> /var/lib/nasdaq-scanner-v2/restore-test.db`.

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
