# Runbook — browser-only operations

Times: owner = Pacific/Auckland, market = America/New_York, technical = UTC. Nothing here needs Windows, local files or Remote Control.

## 0. Prerequisites (owner, one-time, browser)
1. Check `docs/FREE_TIER_LIMITS.md` against the OCI, Alpaca and GitHub consoles.
2. Alpaca: create **Basic** API keys (paper account is fine for data). Never paste them into chat or GitHub.
3. OCI Console → Identity → create compartment `nasdaq-scanner-v2`.

## 1. Provision (W2) — needs owner approval
OCI Console → Cloud Shell:
```bash
git clone https://github.com/<owner>/nasdaq-scanner-v2.git   # private: use a short-lived fine-grained read-only PAT when prompted
cd nasdaq-scanner-v2
ssh-keygen -t ed25519 -f ~/.ssh/scanner_admin -N ''            # admin key lives only in Cloud Shell
export COMPARTMENT_OCID=ocid1.compartment... SSH_ADMIN_PUBKEY_FILE=~/.ssh/scanner_admin.pub BUDGET_EMAIL=<you>
bash deploy/oci/provision_always_free.sh          # dry run
bash deploy/oci/provision_always_free.sh --apply  # only after approval
```

## 2. Host setup
In Cloud Shell: create the two CI identities (private halves go only into GitHub secrets):
```bash
ssh-keygen -t ed25519 -f deploy_key -N '' -C scanner-deployer
ssh-keygen -t ed25519 -f verify_key -N '' -C scanner-verifier
scp -i ~/.ssh/scanner_admin -r deploy .env.example ubuntu@<IP>:/tmp/scanner-setup/
ssh -i ~/.ssh/scanner_admin ubuntu@<IP> "sudo bash /tmp/scanner-setup/deploy/vm/setup_host.sh <IP-with-dashes>.sslip.io '$(cat deploy_key.pub)' '$(cat verify_key.pub)'"
ssh-keyscan -t ed25519 <IP>      # pinned host key -> GitHub secret DEPLOY_KNOWN_HOSTS (compare to console fingerprint)
```
Secrets on the VM (typed directly into the editor, never chat):
```bash
ssh -i ~/.ssh/scanner_admin ubuntu@<IP> sudo nano /etc/nasdaq-scanner/scanner.env
```
Fill in `ALPACA_KEY_ID`, `ALPACA_SECRET_KEY`, and `SCANNER_API_TOKEN_SHA256`. Get the hash from `python3 -m scanner.cli token-new`, run in Cloud Shell, and keep the token in your password manager.
Then delete `deploy_key` and `verify_key` from Cloud Shell once they are stored in GitHub.

## 3. GitHub configuration (browser)
- Settings → Environments: `production` (secrets `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS`), `production-readonly` (`VERIFY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS`).
- Variables: `DEPLOY_ENABLED=true` (only after approval), `PUBLIC_URL=https://<IP-with-dashes>.sslip.io`.

## 4. Release and deploy (W5)
1. Actions → **Release** → version `vX.Y.Z` (must equal `scanner/__init__.py`). Note the SHA256 from the run summary.
2. Actions → **Deploy** → action `deploy`, version, sha256, confirm `I APPROVE deploy vX.Y.Z`. Run outside US market hours (server refuses within ±30 min of the session).
3. Actions → **Verify production** (read-only): health, release, status, denial of arbitrary commands, 401 on `/api/status`.

## 5. Rollback
Actions → Deploy → `rollback`, previous version, confirm `I APPROVE rollback vX.Y.Z`. Code-only. Refused if newer non-additive migrations exist. Never restore an older DB over newer data without an explicit owner decision.

## 6. Activation (milestone 4, separate approvals)
On the VM (Cloud Shell SSH as admin):
```bash
cd /opt/nasdaq-scanner/current
sudo systemd-run --pipe --wait -p EnvironmentFile=/etc/nasdaq-scanner/scanner.env --uid=scanner -p WorkingDirectory=$PWD .venv/bin/python -m scanner.cli universe --force
# validate counts in status, then per worker, each after approval:
sudo systemd-run --pipe --wait -p EnvironmentFile=/etc/nasdaq-scanner/scanner.env --uid=scanner -p WorkingDirectory=$PWD .venv/bin/python -m scanner.cli worker-enable universe
sudo systemctl enable --now scanner-universe.timer
```
Repeat for `daily`, then `intraday`, then `backup`. The daily worker stays disabled until you approve it after validation. Check `calendar-check` once keys work.

## 7. Backup and restore drill (W4)
- Backup: `scanner.cli backup --force` → `backups/scanner-<UTC>.db.gz` + `.sha256`, recorded in the `backups` table. Upload only if `BACKUP_UPLOAD_ENABLED=true`, after the licence check and approval.
- Restore drill (scratch, never over live): `scanner.cli restore-check <file.db.gz> <sha256> /var/lib/nasdaq-scanner/restore-test/r.db`, then delete the scratch copy.
- Recovery from a lost VM: provision a new VM (§1–2), deploy the same release, download the latest backup from the bucket in Cloud Shell, run restore-check, then move the file into place with the API stopped (owner decision).

## 8. Monitoring
Dashboard Status tab and the `/api/status` endpoint show worker last run and failures, feed delay and intraday lag, latest bars, DB size and free disk, and the last backup. Logs: `journalctl -u scanner-api -u 'scanner-worker@*'`. Secrets are redacted.
