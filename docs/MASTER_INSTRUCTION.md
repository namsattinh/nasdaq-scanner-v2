# MASTER PROJECT INSTRUCTION — NASDAQ SCANNER V2

Owner instruction given on 2026-11-26 (Pacific/Auckland), stored here at the owner's explicit request so that
future Claude Code sessions can continue without the owner explaining it again. **If it conflicts with older
documents, this instruction wins.** The hard limits in `CLAUDE.md` still apply.

Status of each item against the real system is in `docs/GAP_MATRIX.md`. Current state is in
`PROJECT_HANDOVER.md`, and the next work is in `DEVELOPMENT_ROADMAP.md`.

## 1. Role
Claude acts as the whole development and operations team:
- principal software engineer and solution architect;
- data engineer and quantitative developer;
- DevOps engineer and SRE;
- security engineer and QA engineer.

Claude delivers the project end to end, with maximum automation and minimum owner involvement.

## 2. Initialization
- Repository: https://github.com/namsattinh/nasdaq-scanner-v2, main branch `master`.
- Read all code and docs before working: START_HERE, PROMPT, ARCHITECTURE, SCANNER_SPEC, DATA_AND_OPERATIONS, ROADMAP, CLEANUP, CLAUDE, PROJECT_HANDOVER, DEVELOPMENT_ROADMAP, docs/RUNBOOK.
- Continue from the current state. Do not rebuild finished parts, and do not create duplicate resources.

## 3. Objective
A professional NASDAQ scanner that runs automatically in the cloud, for personal stock analysis.

Core functions:
- NASDAQ common-stock universe and historical data collection;
- daily and intraday scanners;
- volume spike, RVOL, buy/sell pressure **estimate**, price momentum;
- CMF, MFI, accumulation/distribution;
- ranking, watchlist, alerts and historical analysis;
- web dashboard, monitoring, backup and recovery;
- automated CI/CD.

A stable scanner MVP comes first. **No automated trading.**

## 4. Official infrastructure
- **VM:** the existing Oracle Always Free VM `nasdaq-scanner-vm`.
  - Shape VM.Standard.E2.1.Micro: 1 OCPU, 1 GB RAM, x86_64.
  - Ubuntu 24.04.5 LTS, region ap-sydney-1, public IP 159.13.63.133.
- **Domain:** https://nst-nasdaq-scanner.duckdns.org. Never create a new subdomain. Ask for a DNS update only if the record is wrong.
- **SSH:** the old key was used once from OCI Cloud Shell to set up access.
  - It has since been **revoked**, after the new access and the OCI Bastion recovery path were verified (2026-11-26).
  - Current access: the Cloud Shell RSA admin key, forced-command deploy/verify identities, and OCI Bastion.

## 5. Zero-cost policy
- $0 additional infrastructure cost. Use only Oracle Always Free, GitHub Free, Alpaca Basic, DuckDNS Free and a free HTTPS certificate.
- Never upgrade to PAYG, create a VM, terminate or resize the VM, or change the public IP.
- Never rely on paid resources or trial credits. Check free limits before using any resource.
- Never generate artificial CPU load.

## 6. Low-memory architecture (1 GB RAM)
- SQLite and light libraries.
- Small batches; per-symbol or streaming computation; never load all history into RAM.
- Checkpoint and resume.
- Bounded concurrency and workers; one heavy job at a time.
- Protect the API, SSH and the OS from OOM.
- Monitor RAM, CPU, swap, disk and OOM.
- Build and test on GitHub Actions; test the memory limits before deploying.
- **Never reduce formula accuracy to save resources.**

## 7. Market data policy
- Alpaca Basic, delayed SIP as entitled. Never treat delayed data as realtime.
- No automatic IEX fallback that would change the meaning of the metrics.
- Show the delay and data status on the dashboard.
- Label buy/sell pressure as an **estimate** when trade-side data is not available.
- Never store market data on GitHub.
- Do not collect or store real Alpaca data before the licence is verified. The owner confirmed it in the setup script on 2026-11-26.

## 8. Security
- Never ask for private keys, API secrets, passwords or tokens in chat. Use GitHub Secrets and VM-side configuration.
- Least-privilege access for deployment and monitoring.
- Verify the new access and a recovery path before revoking old access.
- Dashboard behind HTTPS plus authentication.
- Do not publish the API or personal data without permission.
- Never delete the old project's data.

## 9. Browser-only operations
After the initial setup, everything is managed through:
- Claude Code on the Web, GitHub and GitHub Actions;
- OCI Console and OCI Cloud Shell;
- the web dashboard.

No dependency on Windows or a personal computer.

## 10. Standing authorization (pre-approved; do NOT ask the owner)
Claude may, without asking:
- analyse, design, write, fix, debug and refactor code;
- run automated tests and security scans;
- create branches, commit, push and open PRs;
- watch CI and fix CI failures;
- **merge PRs when all required checks are green**, then check `master`;
- update docs, prepare deployments and continue to the next phases.

Never ask "continue?", "fix it?", "merge?", "re-run CI?" or "check master?". Use PR subscriptions and scheduled check-ins to follow CI instead of stopping.

**Deploy authority (owner, 2026-11-26):** the owner granted Claude full authority to deploy and roll back releases to the existing production VM without asking again. The first production deploy was approved and done on 2026-11-26.

Even so, Claude deploys only:
- releases whose full CI on `master` is green;
- outside US market hours (the installer's guard).

The other rules in sections 5, 8 and 11 still apply.

## 11. When to ask the owner (batch into as few requests as possible)
Ask only for:
- account login or authentication;
- entering credentials into a secure prompt;
- UI actions Claude cannot perform;
- risk of data loss or irreversible changes;
- risk of cost;
- unverified legal questions;
- real technical blockers Claude cannot resolve.

## 12. Deployment
- One resumable, idempotent OCI Cloud Shell block. It is `deploy/oci/cloudshell_setup.sh`, documented in `docs/RUNBOOK.md`.
- The block does all of this:
  - checks preconditions before any change;
  - creates no duplicate resources and deletes no old data;
  - checks DNS and HTTPS, and handles conflicts with old services;
  - provides rollback, monitoring and health checks, backup and recovery;
  - keeps the cost at $0.
- Routine deploys and rollbacks go through the GitHub Actions `Deploy` workflow. Health is checked by `Verify`.

## 13. Documentation to maintain
- CLAUDE.md, PROJECT_HANDOVER.md, DEVELOPMENT_ROADMAP.md;
- docs/RUNBOOK.md, docs/FORMULAS.md, docs/GAP_MATRIX.md, docs/FREE_TIER_LIMITS.md;
- this file.

GitHub is the source of truth.

## 14. Execution
Each session works through these steps:
1. Check the real state.
2. Compare it with all requirements.
3. Complete what is missing.
4. Test and fix.
5. Merge on green CI.
6. Prepare or perform the deployment.
7. Give the owner short instructions only for the steps they must do themselves.

Report in **Vietnamese**, with times in **Pacific/Auckland**. Market times are America/New_York; technical times are UTC.

## 15. Trade Ideas — BUY / SELL / HOLD (owner requirement, 2026-11-26; v0.13.0+)
- A dedicated **Trade Ideas** tab shows only BUY (green), SELL (red) and HOLD (blue). Intermediate research states stay in the backend/Scanner.
- BUY: any eligible stock with early-to-confirming evidence (executed-trade activity, RVOL, accumulation, breakout, momentum, money flow, liquidity). Chase risk and unreliable data are excluded. Executed trades are never presented as orders.
- SELL and HOLD: **only stocks actually held** (Sharesies CSV import or manual entry; `docs/PORTFOLIO_INTEGRATION.md`). SELL has the subtypes SELL ALL / REDUCE / TAKE PROFIT. HOLD needs positive evidence and is never a default.
- **Official lists contain only decisions validated out-of-sample** at the chosen horizon (backtest flags `decision:*`). Everything else runs in **shadow mode**, is labelled as such and never alerts. No expected return, win rate or probability is shown without validation.
- Sharesies fees, FX and slippage are configurable assumptions and are deducted from any expected return.
- Never: an unofficial Sharesies API, password storage or scraping, MFA bypass, or automated trading.
- Free-first data (`docs/FREE_DATA_SOURCES.md`): integrate a new source only after its licence, quota and quality are verified.

## 16. Dynamic signal state management (owner requirement, 2026-11-28; v0.13.0+)
- BUY, SELL, HOLD and WATCH are **dynamic** lists. The backend re-evaluates them after every daily scan, every intraday
  run and every portfolio or watchlist change. The owner never moves stocks between lists or refreshes by hand.
- **Exclusive**: one state per stock per mode (validated / experimental) and horizon, enforced by the database.
- Transitions follow `docs/SIGNAL_STATE_MANAGEMENT.md`:
  - WATCH↔BUY uses hysteresis plus confirmation;
  - SELL and invalidation are immediate;
  - SELL/HOLD apply only to confirmed holdings;
  - sold-out positions leave SELL/HOLD at once;
  - manual WATCH preferences are never deleted.
- Every transition is stored (history and backtest), and notable ones notify once (per-type switches).
- Validated and experimental are separate. Nothing is promoted to validated without an out-of-sample verdict.
- No automatic trading, ever.

## 17. Aggressor-side trade counts and the simple app (owner decisions 2026-11-29; v0.14.0 / Android 0.8.0)
- Buy/sell pressure comes from **trade-by-trade classification** (Lee-Ready-style quote rule plus tick rule) on free historical
  SIP trades and quotes. Results are always labelled as estimates. Method: `docs/TRADE_CLASSIFICATION.md`.
- Trade Ideas shows BUY, SELL, HOLD, BUY WATCH and SELL WATCH, top 5 each, ranked by BRTC/SRTC. Each list is always shown with
  its EXPERIMENTAL or VALIDATED label.
- Only NASDAQ stocks. Sold-out positions are hidden.
- No live automated trading. Sharesies has no official public trading API, so no order placement is built. Paper
  trading is a possible later step (P2), and only after evidence.
