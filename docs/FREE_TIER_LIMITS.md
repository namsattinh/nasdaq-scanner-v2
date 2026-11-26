# Zero-cost verification (updated 2026-11-25 evening NZDT)

Rule: **anything not verified is treated as NOT free.** The build session's network blocks docs.oracle.com, docs.github.com and docs.alpaca.markets. Findings come from web-search snippets of the official pages (listed below) plus one direct check. Where only community sources exist, that is stated.

## What was checked
| Item | Finding | Source quality | Impact on design |
|---|---|---|---|
| OCI Ampere A1 | Community/Customer-Connect posts report Always Free A1 **reduced to 2 OCPU / 12 GB total (Aug 2026)**; 4 OCPU instances reported administratively disabled | community (Oracle forum), **not official** | VM sized 1 OCPU / 6 GB; script reads live `limits resource-availability` and stops if short |
| OCI idle reclamation | Idle if over 7 days CPU p95 < 20 %, network < 20 %, memory < 20 % (A1) | official docs (search snippet) | Possible on a quiet scanner. No artificial load (policy). Rebuild from Cloud Shell script + backup is the mitigation |
| OCI block storage / Object Storage sizes | Not confirmed (assumed 200 GB block, 20 GB object) | unverified | 50 GB boot. **No bucket created**; off-VM backups stay disabled until verified |
| GitHub Free | Actions included usage is now a **$12/month** allowance (= 2,000 standard Linux minutes at $0.006); required reviewers / protected branches not on Free private repos | official docs (search snippet) | Estimated use: backend CI ~12 billed min per PR (heavy jobs run only for code changes); Verify ~1 min × 2/weekday ≈ 45 min/month; Android ~10 min per Android change or release (only on `android/**` changes). A normal month is roughly 300–800 of the 2,000 min. With a $0 budget, extra usage is impossible: jobs stop instead of costing money. Workflows use repo secrets, not environments |
| Alpaca Basic | Free; realtime = IEX only (30 WS symbols); SIP history allowed except the most recent 15 minutes | official docs (search snippet) | SIP with cut-off now−20 min; no IEX; `realtime=false` everywhere |
| Alpaca rate limit | 200/min not confirmed | unverified | Client throttles to ≤ ~170 requests/min; daily run ≈ 40–120 requests |
| sslip.io | **Not on the Public Suffix List** (checked against publicsuffix/list on GitHub) → Let's Encrypt limits shared by all users | verified | Default changed to a free **DuckDNS** subdomain (`duckdns.org` IS on the PSL); sslip.io only as fallback |
| Let's Encrypt / Caddy | Free certificates; Caddy auto-renews | well known, not re-checked | — |

## Owner-confirmed (2026-11-25)
- Oracle: Free Tier, account type **Promo** (trial with credits), NOT Pay As You Go.
- **Correction (owner, 2026-11-25):** the existing VM `nasdaq-scanner-vm` is **VM.Standard.E2.1.Micro** (AMD x86-64, 1 GB RAM, 0.48 Gbps, Always Free, not resizable), not A1. The owner keeps it. **V2 runs on this VM; no new VM is created.**
- GitHub: Free plan, all 5 budgets $0, usage blocked when exceeded.
- Alpaca: Basic (free).

## Trial (Promo) rule — important
Oracle's FAQ (search snippets of official pages) says three things:
- During the trial, credits can buy resources **beyond** the Always Free allowance.
- Paid resources are reclaimed when the trial ends.
- If the tenancy has more A1 than the Always Free allowance, **all A1 instances are disabled, then deleted after 30 days**.

V2 creates **no** compute, storage or bucket. It reuses the existing Always Free E2.1.Micro VM, so the trial rule cannot be triggered by V2. The only OCI changes are free configuration: 80/443 ingress rules in the existing security list, and the Bastion agent plugin. The script prints the month-to-date billed cost from the Usage API, which should be 0.00.

## Alpaca data licence status: NOT VERIFIED
- Alpaca support states API data **cannot be redistributed** (https://alpaca.markets/support/redistribute-alpaca-api).
- The binding Market Data Agreement could not be read from the sandbox.
- Code gate: the `daily` and `intraday` workers refuse to run, even with `--force`, until the owner runs `licence-confirm --note ...`. `cloudshell_setup.sh` asks for this separately and stops before collection if it is not confirmed.
- No market data is ever committed to GitHub (enforced by .gitignore, tests and gitleaks). The repo stays private.

## Owner checks (browser, about 5 minutes)
1. **OCI account type**: Console → Billing & Cost Management → *Upgrade and Manage Payment*. It must say Free Tier, **not** Pay As You Go. Also Console → Governance → *Limits, Quotas and Usage*, filter `standard-a1-core-count`: note the available amount.
   Docs: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm · FAQ: https://www.oracle.com/cloud/free/faq/
2. **GitHub billing**: github.com → Settings → Billing and licensing. You should be on the Free plan, with **no payment method or a $0 Actions budget/spending limit**, so overage is impossible.
   Docs: https://docs.github.com/en/billing/reference/product-usage-included · https://docs.github.com/en/actions/concepts/billing-and-usage
3. **Alpaca plan**: dashboard → Market Data / Subscription. It should be *Basic* ($0).
   Docs: https://docs.alpaca.markets/us/docs/about-market-data-api · https://docs.alpaca.markets/us/docs/market-data-faq
4. **Alpaca data storage/backup licence**: read the Market Data Agreement / Terms in the Alpaca dashboard (https://alpaca.markets/disclosures). The question is whether storing historical bars for **personal, non-display, non-redistribution** use, including a private encrypted backup, is permitted. Until you confirm, data stays only on the VM (local backups) and is never published.
5. **DuckDNS** (https://www.duckdns.org): free, browser sign-in. It is not an infrastructure cost.

## Residual risks
- Always Free capacity may be unavailable. The script stops; nothing is charged.
- Idle reclamation can stop the VM. You would recover by re-running the script and restoring a backup. History since the last off-VM backup is lost while upload stays disabled.
- SSH port 22 is open to the internet, because GitHub runner IPs are not fixed. This is mitigated by key-only auth, forced commands (`restrict`), no passwords, and separate deploy and verify identities.
- GitHub Free private repo: no independent reviewer. Deploys are gated by a typed phrase, the release SHA256, master-only, and server-side checks. Repository secrets are readable by any workflow on any branch, so only the owner (and Claude, via approved branches) can push.
