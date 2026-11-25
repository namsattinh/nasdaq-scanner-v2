# Free-tier limits and residual risks

> **UNVERIFIED.** The build session could not reach docs.oracle.com, docs.alpaca.markets or docs.github.com (network allowlist). Numbers below are working assumptions from prior knowledge and **must be re-checked in the official consoles before any provisioning**. If any differs, stop and update this file.

| Service | Assumed free limit | Our planned use | Check where |
|---|---|---|---|
| OCI Ampere A1 | 4 OCPU + 24 GB total across tenancy (Always Free) | 1 OCPU / 6 GB VM | OCI Console → Limits, Quotas and Usage |
| OCI block storage | 200 GB total boot+block, boot ≥ 47 GB | 50 GB boot | same |
| OCI Object Storage | ~20 GB + request limits (Always Free) | compressed daily DB backups, ≤7–14 kept | Console → Object Storage, lifecycle rules |
| OCI outbound data | ~10 TB/month | small | |
| OCI idle reclamation | Always Free VMs with very low CPU/network/memory over 7 days may be reclaimed | real workers only; **no artificial load** | accept risk; backups enable rebuild |
| OCI budgets | free | $1 alert on compartment | Billing → Budgets |
| Alpaca Basic | historical SIP with ~15-min restriction on recent data; realtime = IEX only; ~200 req/min | SIP historical, cut-off now−20 min; ~150 req/day | Alpaca dashboard → plan |
| GitHub Free (private) | ~2,000 Actions min/month, 500 MB artifact/package storage; no required reviewers on environments | CI ≈ 2–4 min/push, docs-only skip | Settings → Billing |

## Residual risks
- GitHub Free private repo: environment protection rules (required reviewers) may be unavailable; approval is enforced by typed confirmation + immutable SHA256 + server-side checks, not by an independent reviewer.
- SSH port 22 is open to the internet (GitHub-hosted runner IPs are not stable). Mitigation: key-only auth, forced commands with `restrict`, separate deploy/verify identities, no shell, no password logins.
- Always Free capacity may be unavailable ("out of host capacity"); then stop and ask.
- Market data licence: storing/redistributing Alpaca data in cloud backups must be checked against Alpaca terms before enabling `BACKUP_UPLOAD_ENABLED`.
