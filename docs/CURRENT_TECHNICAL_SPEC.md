# NASDAQ Scanner V2 — Current Technical Specification

*Kiến trúc, VM, chi phí, dữ liệu, universe, scanner, công thức, ranking, database, API.*

> **Thời điểm audit:** lần 1: 2026-11-26 19:00–21:00 NZDT (v0.9.0). **Cập nhật lần 2: 2026-11-27 ~00:00 NZDT (2026-11-26 ~11:00 UTC)**. Thị trường Mỹ đóng cửa; 26/11 là ngày lễ Thanksgiving.
> **Commit được audit:** `master` @ `66f4ada` (sau PR #24). Backend production **v0.10.0**, Android **0.5.0** (chủ sở hữu xác nhận đã cài trên điện thoại thật, chạy tốt).
> **Thay đổi từ lần 1 sang lần 2** (PR #23): intraday đánh giá mọi nến 5 phút; alert ghi độ trễ; cờ `overextended` (chỉ thông tin); chiến lược backtest chỉ mua mã tăng (engine v2). Các mục bị ảnh hưởng ghi chú "(cập nhật v0.10.0)".
> **Người thực hiện:** Claude (AI agent đã xây dựng hệ thống). Vì người audit cũng là người xây dựng, mọi kết luận đều gắn với bằng chứng (file, hàm, GitHub Actions run, log). Những gì chưa đo được thì ghi rõ là ước tính hoặc chưa xác minh.
> **Không có trong tài liệu:** secrets, API keys, private keys, tokens, mật khẩu, IP VM hoặc dữ liệu thị trường thô có bản quyền. Mọi ví dụ số liệu tính toán đều là **SYNTHETIC** (dữ liệu tổng hợp), có nhãn rõ ràng.

### Quy ước trạng thái dùng trong toàn bộ báo cáo
| Ký hiệu | Ý nghĩa |
|---|---|
| ✅ LIVE | Đã triển khai lên production và đang hoạt động (có bằng chứng Verify/log) |
| 🟦 DEPLOYED-UNTESTED | Đã triển khai nhưng chưa được kiểm chứng trong điều kiện thực tế (phiên giao dịch thật, điện thoại thật…) |
| 🟨 CODE-ONLY | Đã có code và test, nhưng chưa chạy trên production |
| 🔄 IN-PROGRESS | Đang phát triển |
| ⬜ NOT-DONE | Chưa thực hiện |
| ⛔ NOT-FEASIBLE | Không khả thi với điều kiện hiện tại ($0, dữ liệu Alpaca Basic, VM 1 GB) |
| ⏳ PENDING-LIVE | Cần một phiên giao dịch thật để kiểm chứng |
| ❌ NOT VALIDATED | Chưa có bằng chứng thống kê về hiệu quả đầu tư |


**Mục lục:** §2 · §3 · §4 · §5 · §6 · §7 · §8 · §9 · §10 · Phụ lục

## 2. COMPLETE SYSTEM ARCHITECTURE

### 2.1 Thành phần thực tế
| Lớp | Công nghệ (phiên bản thực tế) | Vị trí | Trạng thái |
|---|---|---|---|
| Cloud | Oracle Cloud Infrastructure, region Sydney, tài khoản Free Tier (loại *Promo*) | — | ✅ |
| VM | `nasdaq-scanner-vm`, **VM.Standard.E2.1.Micro** (AMD x86-64; 1 OCPU = 2 vCPU, baseline 1/8 OCPU), 952 MB RAM khả dụng cho OS, swap 2 GB, Ubuntu 24.04.5 LTS. Public IP cố định (không ghi ở đây) | — | ✅ |
| Network | VCN có sẵn; security list mở 22/80/443. SSH chỉ dùng key và forced command (`restrict`); đi qua OCI Bastion cho admin | `deploy/oci/*`, `deploy/vm/*` | ✅ |
| DNS | DuckDNS `nst-nasdaq-scanner.duckdns.org` (tái sử dụng tên cũ; không dùng DuckDNS token trên VM) | — | ✅ |
| HTTPS | **Caddy 2.11.8** (binary tĩnh, `GOMEMLIMIT`), chứng chỉ Let's Encrypt tự gia hạn; reverse proxy tới `127.0.0.1:8731` | `deploy/vm/Caddyfile`, `nsv2-caddy.service` | ✅ |
| Auth | Bearer token. Server chỉ lưu SHA-256 (`SCANNER_API_TOKEN_SHA256`), so sánh constant-time; thiếu cấu hình thì fail-closed (503). OpenAPI/docs tắt. WebSocket xác thực bằng tin nhắn đầu tiên | `scanner/api.py` | ✅ |
| Backend | Python 3.12, **FastAPI 0.162.0**, Starlette 1.10.0, Pydantic 2.14.2, Uvicorn 0.54.0, httpx 0.28.1, websockets 17.4. Phụ thuộc pin bằng hash (`uv pip compile --generate-hashes`) | `scanner/` | ✅ |
| API | 18 route HTTP + 1 WebSocket (`/ws`, push snapshot mỗi 30 s). Middleware ETag/304 | `scanner/api.py` | ✅ |
| Data Collector | Alpaca Market Data v2, `feed=sip`, batch 25 mã, throttle 0.35 s/request; checkpoint trong cùng transaction | `scanner/alpaca.py`, `scanner/collector.py` | ✅ |
| Universe | `nasdaqlisted.txt` (Nasdaq Trader, công khai). Phân loại common stock; chặn refresh nếu danh sách mới < 50% | `scanner/universe.py` | ✅ |
| Scanner Engine | Daily (sau đóng cửa) + Intraday (5 phút, top 10) | `scanner/scan.py`, `scanner/indicators.py` | Daily ✅, Intraday ⏳ |
| Ranking / Signal Engine | Tín hiệu nâng cao + composite score 0–100 (SCORE_VERSION "1") | `scanner/signals.py` | ✅ (tính trong daily scan) |
| Backtesting | Signal evaluation (`evaluate.py`) + backtest (`backtest.py`, ENGINE_VERSION "1"), chạy hằng tuần sau daily scan | | 🟨 chưa chạy production |
| Alert Engine | `daily_candidate` (mỗi candidate) và `intraday_volume` (ngưỡng + cooldown 30 phút); nhãn chất lượng; không bao giờ xoá alert | `scanner/scan.py` | daily ✅, intraday ⏳ |
| Database | SQLite (WAL, busy timeout 30 s), migrations additive (0001, 0002), upsert idempotent | `scanner/db.py`, `scanner/migrations/` | ✅ |
| Cache | Không có cache server. Có ETag/304 (HTTP), `_cached_counts` 60 s trong API, và ETag reuse trong app Android | | ✅ |
| Web Dashboard | HTML/CSS/JS thuần (không framework), canvas chart | `scanner/static/{index.html,app.js,style.css}` | ✅ |
| Android App | Kotlin 2.1.0, AGP 8.7.3, Gradle 8.11.1, Compose BOM 2024.12.01, OkHttp 4.12.0, kotlinx.serialization 1.7.3, core-splashscreen 1.0.1; minSdk 26, targetSdk 35 | `android/` | ✅ |
| Background Monitoring | Android **JobScheduler** chạy định kỳ khoảng 15 phút, cần mạng; không dùng FCM | `android/app/.../monitor/AlertMonitor.kt` | 🟦 chưa xác nhận trên máy thật |
| Notification | 4 kênh Android (critical, standard, vibrate-only, silent); chạm thông báo mở mã cổ phiếu | như trên | 🟦 |
| Repo | GitHub private `namsattinh/nasdaq-scanner-v2` (GitHub Free) | | ✅ |
| CI/CD | GitHub Actions: `ci.yml`, `android.yml`, `release.yml`, `deploy.yml`, `verify.yml` | `.github/workflows/` | ✅ |
| Backup | `sqlite3 .backup` → gzip → SHA-256 → integrity check → restore drill tự động. Giữ 7 bản cục bộ; upload off-VM qua OCI Object Storage PAR chỉ-ghi (lifecycle 30 ngày) | `scanner/backup.py`, `deploy/oci/offsite_backup_setup.sh` | ✅ |
| Disaster Recovery | Script Cloud Shell idempotent (`cloudshell_setup.sh`) + restore backup; rollback sang bản đã cài | `docs/RUNBOOK.md` §4–5 | Rollback đã diễn tập ✅. Dựng lại toàn VM ⬜ chưa diễn tập |
| Monitoring | `verify.yml` (2 lần mỗi ngày làm việc + chạy tay), `health-check` (độ tươi dữ liệu, lỗi worker, tuổi backup, RAM/OOM/disk). Không có alerting ngoài email GitHub khi workflow fail | | ✅ |
| Systemd | `nsv2-api.service`, `nsv2-worker@.service`, timers universe/daily/intraday/backup, `nsv2.slice` (MemoryHigh 550M / Max 600M); API Max 160M; worker Max 256M | `deploy/systemd/` | ✅ |

### 2.2 Lịch chạy (timer, giờ America/New_York, chỉ Mon–Fri)
| Timer | Lịch | Việc |
|---|---|---|
| `nsv2-universe` | 07:05 ET | Tải `nasdaqlisted.txt`, cập nhật/archive mã |
| `nsv2-intraday` | 09:00–17:00 ET, mỗi 15 phút | Thu thập 5-min bars cho top ≤ 10 + intraday scan + alert (bỏ qua nếu không phải phiên) |
| `nsv2-daily` | 17:35 ET | Thu thập daily bars (SIP, cắt now−20′) → daily scan → (hằng tuần) evaluation + backtest |
| `nsv2-backup` | 19:20 ET | Backup + upload off-VM + restore drill |

Tất cả job nặng dùng chung một **khoá toàn cục** (flock), nên mỗi lúc chỉ chạy một job nặng.

### 2.3 Sơ đồ 1: System Architecture
```mermaid
flowchart LR
  subgraph Phone[Android 0.4.0]
    UI[Compose UI] --> VM[AppViewModel]
    VM --> API_C[ScannerApi OkHttp + ETag]
    JS[JobScheduler ~15 min] --> AM[AlertMonitor] --> API_C
    AM --> NOTI[Local notifications]
    KS[(Android Keystore AES-GCM token)]
  end
  subgraph Browser[Web Dashboard]
    WEB[index.html + app.js]
  end
  subgraph OCI[OCI Always Free VM E2.1.Micro 1 GB]
    CADDY[Caddy 2.11.8 HTTPS :443] --> APIS[FastAPI v0.10.0 127.0.0.1:8731]
    APIS --> DB[(SQLite WAL schema v2)]
    W1[universe timer] --> DB
    W2[daily timer: collector + scan + eval/backtest] --> DB
    W3[intraday timer: top10 5-min] --> DB
    W4[backup timer] --> DB
    W4 --> LB[(local backups x7)]
  end
  API_C -- HTTPS Bearer --> CADDY
  WEB -- HTTPS Bearer + WS --> CADDY
  W2 -- SIP historical --> ALP[Alpaca Market Data API]
  W3 -- SIP historical --> ALP
  W1 --> NQ[nasdaqtrader.com nasdaqlisted.txt]
  W4 -- write-only PAR --> OS[(OCI Object Storage bucket, 30-day lifecycle)]
  GH[GitHub Actions] -- SSH forced commands deploy/verify --> OCI
  GH -- releases tar.gz + APK --> REL[GitHub Releases]
  REL -. owner downloads APK .-> Phone
```

### 2.4 Sơ đồ 2: Market Data Flow
```mermaid
sequenceDiagram
  participant T as systemd timer (ET)
  participant C as collector.py
  participant A as Alpaca /v2/stocks/bars (feed=sip)
  participant D as SQLite
  T->>C: daily 17:35 ET (Mon–Fri)
  C->>C: completed_end = now − 20 min; skip unfinished sessions
  loop 127 batches × 25 symbols (start dates grouped ≤35 days)
    C->>A: GET bars timeframe=1Day start=last_ts−3d end=completed_end
    A-->>C: bars (raw, unadjusted)
    C->>D: UPSERT bars + advance scan_state.last_ts (same transaction)
  end
  Note over C,A: 429/5xx → retry ≤5 (Retry-After); 401/403 → abort run. Batch fails → per-symbol retry
```

### 2.5 Sơ đồ 3: Scanner Processing Flow (Daily)
```mermaid
flowchart TD
  S[last completed session d] --> W[window = 20 prior exchange sessions + d]
  W --> R[stream bars symbol by symbol]
  R --> M[metrics_for_session: price, volume, RVOL, avg20, change, close location, CMF20, MFI14, signals, score]
  M --> E{eligible? common AND price≥1 AND avg20≥100k}
  E -- no --> X[ignored]
  E -- yes --> C{candidate? price 1–100, vol≥500k, RVOL≥1.5, abs move≥3%}
  C -- yes --> RK[rank by RVOL desc, abs move desc, symbol]
  RK --> AL[alert daily_candidate per candidate]
  RK --> TOP[intraday_state = top ≤10 for next session]
  C -- no --> O[store top100 by RVOL + top200 by score]
  RK --> P[(scan_runs + scan_results)]
  O --> P
  P --> WK{weekly due?}
  WK -- yes --> EV[evaluate.py + backtest.py → kv / backtest_runs]
```

### 2.6 Sơ đồ 4: Signal Generation Flow
```mermaid
flowchart LR
  B[21 daily bars ≤ d] --> I1[RVOL / avg20 / change]
  B --> I2[ATR14, gap, z-score, vol accel 3d/20d]
  B --> I3[breakout 20d hi/lo, consolidation 10d range/ATR, SMA20 trend]
  B --> I4[CMF20, MFI14, close location]
  I1 & I2 & I3 & I4 --> SC[score: 8 components, direction = sign of change]
  SC --> OUT[score 0–100 + components + coverage]
  I1 --> CAND[candidate rule MVP]
  subgraph Intraday [Intraday top10, 5-min]
    IB[5-min bars ≤ now−20m] --> J1[slot RVOL vs same ET slot ≤20 sessions, ≥10 samples]
    IB --> J2[spike vs ≤12 prior bars, ≥6]
    IB --> J3[momentum 15m, CL, VWAP, CMF/MFI, A/D session]
    J1 & J2 --> AL{slot RVOL≥3 AND spike≥2 or n/a?}
    AL -- yes --> CD{cooldown 30m?}
    CD -- no --> A1[alert shown]
    CD -- yes --> A2[alert stored suppressed]
  end
```

### 2.7 Sơ đồ 5: Android/Web ↔ API
```mermaid
sequenceDiagram
  participant App as Android / Web
  participant C as Caddy (HTTPS)
  participant API as FastAPI
  App->>C: GET /api/market (Bearer, If-None-Match)
  C->>API: proxy 127.0.0.1:8731
  API-->>App: 200 JSON + ETag  |  304 Not Modified
  App->>C: GET /api/ranking?limit=500, /api/intraday, /api/alerts, /api/watchlist
  Note over App: foreground auto-refresh 30 s (15–300 s), backoff ×2 up to 5 min, paused in background
  App->>C: (background) GET /api/alerts?limit=100 every ~15 min (JobScheduler)
  App->>C: GET /api/app/latest (update check)
  App->>C: POST /api/watchlist, DELETE /api/watchlist/{sym}, POST /api/alerts/{id}/suppress
  Note over App,API: Web also opens WS /ws, first message {token}; snapshot every 30 s
```

### 2.8 Sơ đồ 6: CI/CD and Deployment
```mermaid
flowchart LR
  BR[claude/* branch] --> PR[Pull Request]
  PR --> CI[ci.yml: test, gitleaks, memory-budget cgroups, vm-e2e systemd, os-compat 20.04/22.04/24.04]
  PR --> AN[android.yml: build, lint, core tests]
  CI & AN -->|all green| M[merge to master]
  M --> REL[release.yml vX.Y.Z: tests → reproducible tar.gz + x86_64 wheels + SHA256 → GitHub Release]
  M --> AREL[android.yml version X.Y.Z: signed APK, cert check → android-vX.Y.Z]
  REL --> DEP[deploy.yml: typed approval + exact SHA256 + master-only → SSH forced command nsv2deploy]
  DEP --> VMI[installer on VM: verify SHA, offline wheels, migrate (additive), switch symlink, restart]
  VMI --> VER[verify.yml: health, release, status, restricted-identity test, HTTPS /healthz, 401 check, health-check]
  DEP -. rollback vX .-> VMI
```

### 2.9 Sơ đồ 7: Backup and Recovery
```mermaid
flowchart TD
  T[19:20 ET timer] --> B[sqlite backup API → .db]
  B --> G[gzip + SHA-256 + integrity_check]
  G --> L[(keep 7 local)]
  G --> U[PUT to OCI Object Storage via write-only PAR, MD5, If-None-Match]
  G --> D[restore drill: decompress → integrity → compare table counts]
  D --> H[health-check: backup age, drill ok, upload ok]
  subgraph Recovery
    R1[app bug] --> RB[deploy.yml rollback vPrev]
    R2[DB corrupt] --> RS[restore latest local backup]
    R3[VM lost/reclaimed] --> CS[cloudshell_setup.sh → new install → restore off-VM backup]
  end
```
Lưu ý: kịch bản R3 có nghĩa là dựng lại VM. Quy định hiện tại **cấm tạo VM mới** nếu không có chủ sở hữu, nên R3 cần chủ sở hữu quyết định. Kịch bản này **chưa được diễn tập**.

## 3. VM CONFIGURATION AND MINIMUM REQUIREMENTS

### 3.1 Cấu hình hiện tại
Nguồn: Verify 2026-11-26 06:25 UTC, run 45768036650 (v0.9.0), và lần chạy lại 10:51 UTC, run 45805057487 (v0.10.0), trừ khi ghi khác.

| Mục | Giá trị | Nguồn |
|---|---|---|
| Cloud provider / Region | Oracle Cloud (OCI) / ap-sydney-1 | chủ sở hữu, CLAUDE.md |
| Shape | VM.Standard.E2.1.Micro (Always Free, không resize được) | chủ sở hữu |
| CPU | AMD x86-64; 1 OCPU = **2 vCPU** (`cpus: 2`), CPU baseline 1/8 OCPU (burstable) | Verify `system.cpus`; tài liệu OCI (chưa đọc lại trong phiên này) |
| RAM | **952 MB** tổng (OS thấy) | `mem_total_mb` |
| RAM khả dụng lúc audit | **536 MB** (v0.9.0) / **534 MB** (v0.10.0) | `mem_available_mb` |
| Swap | 2,047 MB, đang dùng ~69 MB | `swap_total_mb`/`swap_free_mb` |
| OS | Ubuntu 24.04.5 LTS | chủ sở hữu, CLAUDE.md |
| Disk | boot volume ~47–50 GB; **còn trống 38.3 GB** | `disk_free_mb: 38333` → 38278 |
| Database | 756,544 bars, 5,609 symbols. Dung lượng file DB **không có trong output health**. Ước tính ~150 MB: membench 875k bars cho DB 164.5 MB | ước tính |
| Backup | **33.4 MB** (gzip) mỗi bản; 7 bản cục bộ ≈ 234 MB; off-VM ~30 bản ≈ 1 GB | backup log |
| Network | Không đo. Ước tính: daily ~127 request Alpaca (vài MB); intraday ≤ 10 mã × 32 lần/ngày; app polling (ETag 304 nên rất nhỏ) | ước tính |
| Load | load 1m 0.74, 5m 0.32 (thời điểm audit, không có job nặng) | Verify |
| OOM kills từ lúc boot | **0** | Verify |

### 3.2 Bộ nhớ và thời gian: số đo thực tế
**Benchmark** chạy trong **cgroup thật** (`systemd-run -p MemoryMax=… -p MemorySwapMax=0`), quy mô production 3,500 mã × 365 ngày daily + 10 mã intraday. CI run 45768087405, job `memory-budget` (2026-11-26 06:32 UTC), runner GitHub ubuntu-24.04:

| Phase | Peak RSS | Budget | MemoryMax | Thời gian (runner CI) |
|---|---|---|---|---|
| Backfill 875,000 bars | 45.5 MB | 150 MB | 256M | 26.8 s |
| Daily (scan + evaluation + backtest) | **85.5 MB** | 150 MB | 256M | 333.5 s, trong đó evaluation 73.5 s và backtest 259 s |
| Intraday (10 mã) | 62.1 MB | 150 MB | 256M | 0.8 s |
| Backup + restore drill | 39.4 MB | 100 MB | 256M | 8.1 s |
| API dưới tải (210 request, 0 lỗi) | 77.5 MB | 120 MB | 160M | 5.5 s |

**Production thực tế:**
- Daily collector + scan phiên 25/11: **126 s** (23:36:52 → 23:38:58 UTC), 127 batches, 0 lỗi. Thời gian này đã gồm mạng.
- Backup production: 34 s (06:18:57 → 06:19:31 UTC), gồm upload và drill.

| Chỉ số | Có số liệu? |
|---|---|
| Idle RAM | Gián tiếp: ~416 MB đang dùng (952 − 536), gồm OS, page cache, API, Caddy. Không có số tách riêng từng process |
| Peak RAM production | ⬜ Chưa đo trên VM. Health chỉ đo thời điểm chạy. Cần thêm ghi nhận `memory.peak` của cgroup vào worker_runs (đề xuất §25) |
| CPU utilization | ⬜ Không có chuỗi thời gian. Load average tại thời điểm audit ở trên |
| Disk I/O | ⬜ Không đo |
| API response time | CI: 210 request trong 5.5 s (~26 ms/request trên runner). Production: ⬜ chưa đo |
| Thời gian backtest trên VM | ⬜ Chưa chạy. Ước tính 5–20 phút: runner CI mất 259 s, VM chậm hơn nhiều vì baseline 1/8 OCPU |
| Swap | 69 MB đang dùng |

### 3.3 Cấu hình tối thiểu
Peak cộng dồn ước tính khi API phục vụ trong lúc daily job chạy: OS + systemd ~150–200 MB, Caddy ~30–40 MB, API ~80 MB, worker ~90 MB, tổng **≈ 350–420 MB**.

| Kịch bản | Tối thiểu (ước tính) | 1 OCPU/1 GB (hiện tại) | 1/2 GB | 1/4 GB | 2/8 GB |
|---|---|---|---|---|---|
| A. Scanner MVP (daily + intraday top 10 + API) | ~400 MB RAM, CPU burst ngắn | **Đủ**, đã chứng minh | Thoải mái | Dư | Dư |
| B. Toàn bộ chức năng hiện tại (+ evaluation/backtest hằng tuần) | ~450 MB peak | **Đủ** theo benchmark (85.5 MB cho job nặng). Backtest sẽ chậm (vài–vài chục phút) vì 1/8 OCPU | Đủ | Dư | Dư |
| C. Advanced backtesting (nhiều cấu hình, tham số quét, intraday history dài) | 1–2 GB, CPU nhiều | **Không phù hợp**; nên chạy offline trong GitHub Actions (7 GB RAM/runner) trên snapshot, nhưng cần xem lại giấy phép dữ liệu trước khi đưa dữ liệu ra khỏi VM | Hạn chế | Được | Tốt |
| D. AI/ML | Train: 2–8 GB. Inference mô hình nhỏ (logistic/GBM nhỏ): < 50 MB | Chỉ **inference** mô hình rất nhỏ. Train phải ngoài VM | Inference | Train nhỏ | Train vừa |
| E. Nhiều thiết bị Android cùng lúc | Mỗi app ~1 request/30 s, phần lớn 304 | Đủ cho **vài chục** thiết bị (ước tính từ 26 ms/request và cache) | Đủ | Dư | Dư |

**Đánh giá:**
- VM hiện tại **đủ** để vận hành ổn định chức năng hiện có. Bằng chứng: 0 OOM, peak dưới budget, swap gần như không dùng.
- Hai rủi ro chính:
  1. CPU baseline thấp, nên backtest/evaluation trên VM có thể chạy lâu. Khoá heavy-job đảm bảo không chồng lấn, nhưng có thể làm trễ backup.
  2. Không có headroom cho mở rộng lớn (intraday toàn thị trường, ML train).

Không tạo hoặc nâng cấp VM trong audit này.

## 4. COST AND FREE-TIER AUDIT

| Hạng mục | Chi phí hiện tại | Giới hạn free | Mức dùng | Rủi ro | Cơ chế chặn chi phí |
|---|---|---|---|---|---|
| OCI Compute (E2.1.Micro) | $0 (Always Free) | 2 instance E2.1.Micro | 1 (VM có sẵn) | **Thu hồi VM nhàn rỗi** (xem dưới) | Không tạo/resize VM; tài khoản không phải PAYG |
| Block Storage | $0 | 200 GB tổng (tài liệu OCI; chưa xác minh lại trong phiên này) | ~47–50 GB boot | Thấp | Không tạo volume mới |
| Object Storage | $0 dự kiến | 20 GB + 50k request/tháng (tài liệu Always Free; chưa xác minh lại trong phiên này) | ~33 MB/ngày × 30 ngày ≈ **1 GB**; ~22 PUT/tháng | Thấp | Lifecycle xoá bản > 30 ngày; PAR chỉ-ghi |
| Network egress | $0 | 10 TB/tháng | rất nhỏ | Thấp | — |
| GitHub Actions (private) | $0 | 2,000 phút/tháng (tương đương $12), budget $0, chặn khi vượt | **Chưa đo chính xác.** Ngày 25–26/11 có ~21 PR + 14 release, mỗi PR backend ~25–35 phút runner, Android ~6–10 phút. Ước tính đã dùng **~600–1,000 phút** trong tháng 11 | **Trung bình**: nhịp phát triển hiện tại có thể vượt 2,000 phút/tháng; khi vượt, CI dừng (không mất tiền) | Budget $0; heavy jobs chỉ chạy khi đổi code; chủ sở hữu nên kiểm tra Billing → Usage |
| GitHub Releases | $0 | không giới hạn số release; ≤ 2 GB/file | ~4.4 MB tar.gz + ~7.4 MB APK mỗi bản | Thấp | — |
| Alpaca | $0 (Basic) | 200 request/phút (snippet tài liệu, chưa xác minh) | daily ~130 request; intraday ≤ 10 mã/15 phút | Thấp | Client throttle ~170/phút |
| DuckDNS | $0 | — | 1 tên | Thấp | — |
| HTTPS (Let's Encrypt qua Caddy) | $0 | giới hạn rate theo domain | gia hạn 60–90 ngày/lần | Thấp | — |
| Notifications | $0 | JobScheduler + local notifications; **không** dùng FCM | — | — | — |
| Backup | $0 | trong Object Storage free | ~1 GB | Thấp | lifecycle 30 ngày |
| Android distribution | $0 | GitHub Releases (private, cần đăng nhập) | — | — | Không dùng Google Play (phí $25) |

**Chi phí hiện tại:**
- Theo thiết kế: **$0**. Script setup in chi phí month-to-date từ OCI Usage API (kỳ vọng 0.00).
- Claude **không truy cập được** OCI Billing hay GitHub Billing từ sandbox, nên con số $0 dựa trên cấu hình, chưa phải hoá đơn.
- **Chi phí dự kiến hàng tháng:** $0.
- **Không coi trial là bằng chứng miễn phí lâu dài.** Tài khoản OCI đang là *Promo* (trial có credit). V2 **không** dùng tài nguyên trả phí: VM, volume và bucket đều thuộc hạn mức Always Free. Khi trial hết, tài nguyên trả phí bị thu hồi; tài nguyên Always Free được giữ.
- **Việc chủ sở hữu nên làm:** kiểm tra Billing → Cost Analysis = $0.00 sau khi trial kết thúc.

**Nguy cơ Oracle thu hồi VM Always Free:**
- Theo tài liệu OCI (snippet), instance Always Free bị coi là *idle* nếu trong 7 ngày CPU p95 < 20%, network < 20% (và memory < 20% với A1).
- Scanner chủ yếu nhàn rỗi, nên **về lý thuyết VM có thể bị coi là idle**. Chính sách dự án **cấm tạo tải giả**.
- **Mức độ:** trung bình, chưa thể định lượng. VM đã chạy từ dự án cũ; chưa ghi nhận bị thu hồi.

**Khả năng phục hồi:**
- Có backup off-VM hằng ngày (giữ 30 ngày) và script dựng lại idempotent.
- Mất tối đa ~1 ngày dữ liệu; dữ liệu Alpaca có thể tải lại 365 ngày.
- Cần chủ sở hữu phê duyệt dựng VM và đăng nhập Cloud Shell. Quy trình đầy đủ **chưa diễn tập**.
- **PAR upload hết hạn sau 365 ngày** (khoảng 11/2027). Cần nhắc gia hạn.

## 5. MARKET DATA SOURCE AND QUALITY

| Mục | Thực tế |
|---|---|
| Provider | Alpaca Market Data API v2 (`https://data.alpaca.markets`) |
| Gói | **Basic** (miễn phí) |
| Feed | **SIP** (toàn thị trường Mỹ), chỉ dùng dữ liệu **lịch sử**. Không fallback IEX: client từ chối mọi feed khác (`scanner/alpaca.py`) |
| Realtime? | **Không.** `completed_end = now − 20 phút`; mọi run/alert lưu `realtime=false` |
| Độ trễ thực tế | Tối thiểu 20 phút so với thời điểm bar hoàn thành, cộng chu kỳ intraday 15 phút và thời gian xử lý, nên **20–35+ phút** khi dữ liệu đến backend. Với điện thoại: thêm ≤ 30 s nếu app mở, hoặc ~15+ phút nếu chạy nền. ⏳ chưa đo trong phiên thật |
| Rate limit | 200/phút (snippet tài liệu, chưa xác minh); client giới hạn ~170/phút (0.35 s/request) |
| Tần suất thu thập | Daily: 1 lần/ngày làm việc, 17:35 ET. Intraday: mỗi 15 phút, 09:00–17:00 ET, chỉ top ≤ 10 |
| Daily coverage | 3,160 mã active common được yêu cầu; **3,160 OK, 0 lỗi** (25/11) |
| Intraday coverage | ⏳ chưa thu thập (intraday chưa chạy) |
| Lịch sử | Daily: giới hạn **365 ngày lịch** (~251 phiên). Production: 756,544 bars / 3,160 mã ≈ **239 bars/mã**. Intraday: tối đa 60 ngày (backfill đầu 45 ngày) |
| Ngày sớm nhất / mới nhất | Mới nhất: 2026-11-25. Sớm nhất: ước tính ~2025-11-25 theo giới hạn 365 ngày; **chưa truy vấn trực tiếp** |
| Missing data | Phiên thiếu trong baseline 20 phiên thì RVOL/avg20 = None và mã không thể là candidate. 25/11: `baseline_unavailable = 15` mã |
| Corporate actions / splits | Bars **chưa điều chỉnh** (raw). Live scan **không** phát hiện split, nên một split có thể tạo "biến động" giả trong ngày split. Backtest loại các cửa sổ có gap qua đêm > 45% hoặc tỷ lệ gần tỷ lệ split (2–50) |
| Delisted | Metadata archive sang `symbol_archive` với `active=0`; bars và alerts được giữ. Mã đã huỷ niêm yết trước khi bắt đầu thu thập **không có** (survivorship bias) |
| Lịch giao dịch | Theo quy tắc: lễ NYSE/Nasdaq, Juneteenth, Good Friday, đóng cửa sớm (3/7, sau Thanksgiving, 24/12), DST (`zoneinfo`); `calendar-check` so với Alpaca calendar và lưu override |
| Múi giờ | Lưu UTC; thị trường America/New_York; hiển thị Pacific/Auckland |

**Số liệu production (25–26/11/2026):**

| Chỉ số | Giá trị |
|---|---|
| Mã trong `nasdaqlisted.txt` | **5,609** |
| Active common stocks (sau phân loại, ADR loại) | **3,160** |
| Bị loại khỏi common (ETF, warrant, right, unit, preferred, ADR, unknown…) | 2,449 |
| Có bar phiên 25/11 | 3,032 |
| Eligible (giá ≥ $1, avg20 ≥ 100k) | **1,835** |
| Daily candidates | **53** |
| Thiếu baseline | 15 |
| Tổng bars | 756,544 (theo các phần trên, gần như toàn bộ là daily; chưa truy vấn tách theo timeframe) |
| Intraday bars | 0 dự kiến (intraday chưa chạy) |
| Mã lỗi thu thập | 0 |
| Tỷ lệ đủ dữ liệu | 3,032/3,160 = 95.9% có bar phiên 25/11 (phần còn lại có thể là halt, mã mới hoặc ngừng giao dịch). Trong số mã có bar, 15 (0.5%) thiếu baseline |

**Giấy phép dữ liệu Alpaca:**
- Trạng thái: **chủ sở hữu tự xác nhận** bằng lệnh `licence-confirm` trong script setup ngày 26/11/2026 (`LICENCE OK`). Code chặn mọi thu thập trước bước này.
- **Claude chưa xác minh độc lập**: Market Data Agreement không đọc được từ sandbox. `docs/FREE_TIER_LIMITS.md` vẫn ghi "NOT VERIFIED" cho phần thẩm định của Claude.
- Căn cứ chính thức đã biết: trang hỗ trợ Alpaca nói dữ liệu API **không được phân phối lại** (https://alpaca.markets/support/redistribute-alpaca-api).
- Hệ quả thiết kế:
  - repo private, không commit dữ liệu thị trường (có test + gitleaks);
  - không phân phối dữ liệu trong gói review;
  - backup off-VM là bản lưu riêng tư của chủ sở hữu.
- **Câu hỏi còn mở:** dữ liệu SIP lấy qua gói Basic có được lưu trữ dài hạn và dùng cho hiển thị cá nhân (non-display / personal) không? Chủ sở hữu cần đọc Market Data Agreement và lưu bằng chứng.

## 6. STOCK UNIVERSE AND ELIGIBILITY RULES
Nguồn: `scanner/universe.py::classify`, `scanner/scan.py::is_eligible/is_candidate`, `scanner/config.py`.

| Quy tắc | Giá trị thực tế | Lý do chọn |
|---|---|---|
| Sàn | NASDAQ (`nasdaqlisted.txt`), mã `Test Issue=Y` bị loại | Mục tiêu dự án |
| Common stock | Tên chứa "Common Stock/Shares" hoặc "Ordinary Shares" | Loại sản phẩm phái sinh/quỹ |
| ETF / NextShares / fund | Loại | Không phải cổ phiếu doanh nghiệp |
| ADR | **Loại** (mặc định `INCLUDE_ADR=false`) | Thận trọng: nhiều ADR có thanh khoản/giờ giao dịch khác. Chủ sở hữu duyệt MVP |
| Preferred, warrant, right, unit, notes | Loại theo tên; mã 5 ký tự tận cùng W/R/U cũng bị loại | Không phải common |
| Tên không rõ | Loại, báo `unknown` | Thận trọng |
| **Eligibility** (ranking, scanner, alert) | common AND **giá ≥ $1** AND **avg20 volume ≥ 100,000** | Lọc penny cực thấp và mã không có thanh khoản |
| **Daily candidate** | giá **$1–$100**, volume phiên ≥ **500,000**, **RVOL ≥ 1.5**, **\|biến động\| ≥ 3%**, avg20 ≥ 100,000 | Ngưỡng MVP do chủ sở hữu duyệt 25/11/2026. Không dựa trên tối ưu thống kê |
| Giá tối đa | $100 (chỉ cho candidate) | MVP: tránh cổ phiếu giá cao. **Hệ quả:** loại các mã vốn hoá lớn giá > $100 |
| Dollar volume tối thiểu | ⬜ không có ngưỡng lọc. Chỉ dùng làm 5 điểm "liquidity" trong score (avg20 $ volume ≥ $5M) | — |
| Market cap | ⛔ không có dữ liệu (Alpaca Basic không cung cấp; `nasdaqlisted.txt` không có) | — |
| Volatility | ⬜ không lọc. ATR14% chỉ hiển thị và có filter trong app | — |
| Penny stock | Giá < $1 không eligible. Alert < $2 gắn nhãn `low_price`. Daily candidate từ $1 vẫn hợp lệ | — |
| Delisted | `active=0`, không scan nữa; dữ liệu giữ lại | — |

**Đánh giá rủi ro:**
- **Bỏ sót:**
  - cổ phiếu > $100 (nhiều mã tăng trưởng chất lượng);
  - mã có biến động < 3% nhưng đang tích luỹ (đúng loại "sớm" mà chủ sở hữu muốn);
  - ADR;
  - mã mới niêm yết < 21 phiên (thiếu baseline);
  - mã có ngày bị halt trong baseline.
- **Chọn nhầm mã thanh khoản thấp/dễ thao túng:**
  - ngưỡng $1 và avg20 100k cổ phiếu vẫn cho phép mã ~$1–2 với dollar volume chỉ ~$100–200k/ngày;
  - daily candidates xếp hạng thuần theo RVOL, nên mã nhỏ có RVOL 15–20× dễ lên top. Kịch bản synthetic #4 ở §26 xác nhận điều này: mã $1.01 có RVOL 18× và là candidate;
  - không có cờ pump-and-dump, không có lọc spread (không có dữ liệu quote).

## 7. DAILY SCANNER ENGINE
Code: `scanner/workers.py::run_daily` → `collector.collect("1Day")` → `scanner/scan.py::run_daily_scan`.

| Mục | Thực tế |
|---|---|
| Thời điểm | 17:35 ET, Mon–Fri (= 11:35 NZDT ngày hôm sau, mùa hè NZ). Không chạy nếu phiên chưa hoàn thành (close > now − 20′) |
| Tần suất | 1 lần/ngày làm việc |
| Đầu vào | Daily bars SIP của mọi mã active (`symbols.active=1`) |
| Lookback | Phiên tín hiệu d + **20 phiên giao dịch trước đó** (theo lịch sàn). ATR cần 15 bars, ROC5 cần 6, price acceleration cần 11 |
| Eligibility | §6 |
| Candidate | §6 (5 điều kiện cùng lúc) |
| Chỉ báo | §9 |
| Ranking candidate | **RVOL giảm dần → \|change\| giảm dần → symbol** (`rank_key`). **Không** dùng composite score |
| Ranking phụ | `/api/ranking`: mọi mã eligible đã lưu, xếp theo composite score (Android dùng; web chưa dùng) |
| Lưu trữ | `scan_runs` (stats) + `scan_results`: tất cả candidates + top 100 eligible theo RVOL + top 200 eligible theo score (giới hạn dung lượng) |
| Output khác | Alert `daily_candidate` cho **mỗi** candidate; `intraday_state` = 10 candidate đầu cho phiên kế tiếp |
| Hậu xử lý | Hằng tuần (≥ 6 ngày từ lần trước): `refresh_evaluation`, rồi `refresh_backtest` |

**Pseudocode (đúng với code):**
```
end = now − 20min
d   = last completed session ≤ end            # unfinished bar never used
win = previous_sessions(d, 20) + [d]
for symbol in stream(bars in win, active symbols, ordered):   # 1 symbol in memory at a time
    cur = bar(d); if none: skip
    complete = (all 20 prior sessions have a bar)
    rvol  = vol(d) / mean(vol prior20)          if complete else None
    avg20 = mean(vol prior20)                   if complete else None
    chg   = close(d)/close(d−1) − 1             if bar(d−1) else None
    cl    = (2C − H − L)/(H − L)                if H>L else None
    cmf20, mfi14, signals(...), score(...)
    eligible  = is_common and close ≥ 1 and avg20 ≥ 100k
    candidate = eligible and 1 ≤ close ≤ 100 and vol ≥ 500k and rvol ≥ 1.5 and |chg| ≥ 3% and avg20 ≥ 100k
cands = sort(candidates, by −rvol, −|chg|, symbol); rank = 1..n
store run + results; alert(daily_candidate) for each; intraday_state = cands[:10]
```

**Số liệu thật (phiên 25/11/2026):**
- 3,160 mã được yêu cầu;
- 3,032 có bar;
- 1,835 eligible;
- **53 candidates**;
- 15 thiếu baseline;
- toàn bộ collector + scan mất 126 s.

**Một mã được chọn** khi đồng thời thoả: common, $1–$100, volume ≥ 500k, RVOL ≥ 1.5, |biến động| ≥ 3%, avg20 ≥ 100k.

**Một mã bị loại** khi rơi vào bất kỳ trường hợp nào sau:
- không phải common hoặc là ADR;
- giá < $1 hoặc > $100;
- volume < 500k;
- RVOL < 1.5;
- |biến động| < 3%;
- thiếu bất kỳ phiên nào trong 20 phiên baseline;
- không có bar phiên d.

**Giới hạn:**
- Chỉ 1 lần/ngày, sau đóng cửa: tín hiệu luôn có sau khi biến động đã xảy ra.
- Xếp theo RVOL ưu tiên mã nhỏ có đột biến volume.
- Không có cơ chế hướng: tăng và giảm như nhau.
- Split trong ngày d tạo biến động giả.
- Ngưỡng cố định, chưa được kiểm chứng.

## 8. INTRADAY SCANNER ENGINE
Code: `scanner/workers.py::run_intraday`, `scanner/scan.py::run_intraday_scan`, `intraday_metrics_for`.

| Mục | Thực tế |
|---|---|
| Universe | **Chỉ ≤ 10 mã** trong `intraday_state`: 10 candidate đầu (theo RVOL) của daily scan **phiên trước** |
| Có scan toàn NASDAQ trong phiên? | **Không** |
| Tần suất | Timer 15 phút, 09:00–17:00 ET. Mỗi lần: thu thập 5-min bars (≤ now−20′) của ≤ 10 mã, rồi scan |
| Bar được đánh giá | **v0.10.0:** **mọi** bar 5 phút hoàn thành của phiên hiện tại mà chưa từng được đánh giá. Checkpoint lưu ở `kv intraday.last_eval.<SYM>`, theo thứ tự thời gian để cooldown đúng. Ranking vẫn mô tả bar mới nhất. *Lần audit 1 (v0.9.0):* chỉ bar mới nhất, nên 2/3 số bar bị bỏ qua. `scanner/scan.py::run_intraday_scan`, `_IntradayContext` |
| Slot RVOL (time-of-day RVOL) | volume bar / trung bình volume **cùng khung giờ ET** của ≤ 20 phiên trước; cần ≥ 10 mẫu |
| Volume spike | volume bar / trung bình ≤ 12 bar trước trong cùng phiên; cần ≥ 6 |
| Volume acceleration (intraday) | ⬜ không có (chỉ có ở daily) |
| Momentum | close / close 15 phút trước (cùng phiên) − 1 |
| Price acceleration (intraday) | ⬜ không có |
| VWAP | Σ(typical price × volume)/Σ volume các bar trong phiên; `price_vs_vwap` |
| Breakout (intraday) | ⬜ không có |
| Buy/sell pressure (ước lượng) | close location của bar cuối, CMF20/MFI14 trên 20/15 bar 5-phút gần nhất (có thể vắt qua phiên trước), A/D trong phiên |
| Ranking | slot RVOL giảm dần |
| Alert | `intraday_volume`: eligible AND slot RVOL ≥ 3.0 AND (spike ≥ 2.0 hoặc spike không có). Lặp lại trong 30 phút thì lưu nhưng **suppressed** (vẫn xem được). **v0.10.0:** ghi thêm `bar_end_utc`, `detected_at`, `detect_latency_s` |

**Trả lời các câu hỏi:**
- *Có thể bỏ sót cổ phiếu bất ngờ tăng mạnh trong phiên?* **Có, chắc chắn.** Mọi mã ngoài top 10 của hôm trước đều không được theo dõi trong phiên. Mã "chạy" đột ngột chỉ xuất hiện trong daily scan **sau khi phiên kết thúc**.
- *Phát hiện trước khi giá tăng mạnh?* Chỉ trong trường hợp hẹp: mã đã nằm trong top 10 từ hôm trước **và** volume tăng trước giá. Không có bằng chứng thực nghiệm. ⏳ ❌
- *Độ trễ từ lúc tín hiệu hình thành đến Android*:

| Bước | Độ trễ |
|---|---|
| Bar 5 phút hoàn thành | 0 |
| SIP lịch sử khả dụng (cắt now − 20′) | +20 phút |
| Chờ lần chạy timer 15 phút kế tiếp | +0–15 phút |
| Thu thập + scan (10 mã) | +vài giây đến ~1 phút |
| **Tổng tại backend** | **≈ 20–36 phút** |
| App đang mở (auto-refresh 30 s) | +≤ 30 s |
| App nền (JobScheduler, có thể bị Doze trì hoãn) | +0–15 phút (hoặc lâu hơn) |
| **Tổng tới điện thoại** | **≈ 20–50+ phút** (⏳ chưa đo thực tế; từ v0.10.0 phần backend được ghi trên từng alert và hiển thị trong app) |

- *Ảnh hưởng của độ trễ Alpaca:*
  - Với độ trễ 20–50 phút, tín hiệu intraday **không dùng được cho giao dịch trong ngày kiểu bắt điểm vào sớm**. Phần lớn đột biến volume/giá trong phiên đã diễn ra xong khi tín hiệu tới.
  - Dùng hợp lý nhất cho: nhận biết mã đáng xem lại cuối phiên hoặc ngày hôm sau.
- *Kết quả kiểm thử:*
  - Chỉ có test synthetic (`tests/test_scan.py`) và membench (10 mã, 62.1 MB, 0.8 s).
  - **Chưa có kết quả phiên thật** (⏳ phiên đầu: Thứ Sáu 27/11/2026, đóng cửa sớm 13:00 ET).

## 9. COMPLETE TECHNICAL INDICATOR INVENTORY

**Quy ước chung:**
- Thiếu dữ liệu trả `None`, không trả 0. Daily dùng 20 phiên **trước** phiên d cộng phiên d; không dùng dữ liệu sau d.
- **Không chỉ báo nào đã được kiểm định hiệu quả** trên dữ liệu thật. Cột "Kiểm thử/backtest" chỉ nói về kiểm thử phần mềm. Mọi giá trị dự báo: ❌ NOT VALIDATED.

### 9.1 Định nghĩa (đúng theo code)
| # | Chỉ báo | Công thức trong code | File::hàm | Input | Lookback | Ngưỡng | Output |
|---|---|---|---|---|---|---|---|
| 1 | Price change | C_d / C_{d−1} − 1 | `indicators.py::pct_change` | daily close | 1 | candidate \|x\| ≥ 3% | ℝ (tỷ lệ) |
| 2 | Relative Volume (RVOL) | V_d / mean(V_{d−20..d−1}) | `indicators.py::daily_rvol` | daily volume | 20 phiên, phải đủ 20 | candidate ≥ 1.5; flag `rvol_ge_3` | ≥ 0 |
| 3 | Average volume (avg20) | mean(V_{d−20..d−1}) | `indicators.py::avg_volume` | daily volume | 20 | eligible ≥ 100k | cổ phiếu |
| 4 | Volume z-score / Unusual volume | (V_d − μ)/σ_sample của 20 phiên trước; σ = 0 thì None | `signals.py::volume_zscore` | daily volume | 20 | `unusual_volume` z ≥ 3 | ℝ |
| 5 | Volume acceleration | mean(V của 3 phiên gần nhất, gồm d) / mean(V 20 phiên trước) | `signals.py::daily_signals` | daily volume | 3 vs 20 | flag ≥ 2 | ≥ 0 |
| 6 | Dollar volume (liquidity) | mean(C × V) của 20 phiên trước | `signals.py::daily_signals` | daily | 20 | score: ≥ $5M | USD |
| 7 | Buy/Sell pressure **(ước lượng)** = close location | (2C − H − L)/(H − L); H = L thì None | `indicators.py::close_location` | 1 bar OHLC | 1 | flag ≥ 0.5 "buy_pressure_est", ≤ −0.5 "sell_pressure_est" | [−1, 1] |
| 8 | CMF (Chaikin Money Flow) | Σ(MFM × V)/ΣV, MFM = close location (0 nếu H = L) | `indicators.py::cmf` | OHLCV | 20 bar | flag ±0.1 | [−1, 1] |
| 9 | MFI (Money Flow Index) | 100 − 100/(1 + PosMF/NegMF), TP = (H+L+C)/3 | `indicators.py::mfi` | OHLCV | 14 (+1) | flag ≥ 80 / ≤ 20 | [0, 100] |
| 10 | A/D (Accumulation/Distribution) | Σ MFM × V (cộng dồn) | `indicators.py::accumulation_distribution` | 5-min OHLCV **trong phiên** | phiên | — | ℝ (chỉ intraday) |
| 11 | Momentum ROC5 (daily) | C_d / C_{d−5} − 1 | `signals.py::roc` | close | 5 | flag `momentum_up_5pct` dùng change ≥ 5% (khác ROC5) | ℝ |
| 12 | Momentum 15m (intraday) | C_t / C_{t−15′} − 1 (cùng phiên) | `indicators.py::momentum` | 5-min close | 15′ | — | ℝ |
| 13 | Price acceleration | ROC5(d) − ROC5(d−5) | `signals.py::daily_signals` | close | 11 phiên | flag > 0.05 | ℝ |
| 14 | SMA20 / Trend | C_d / mean(C 20 phiên trước) − 1 | `signals.py::daily_signals` | close | 20 | flag above/below | ℝ |
| 14b | **Extension / Overextended** (v0.10.0) | (C_d − SMA20 của 20 phiên trước) / ATR14; `overextended_up` ≥ +3, `overextended_down` ≤ −3. **Không** vào score | `signals.py::daily_signals`, `OVEREXTENDED_ATR` | OHLC | 20 + 15 | ±3 ATR | ℝ (đơn vị ATR) |
| 15 | ATR14 % | mean(TR 14 phiên gần nhất, gồm d) / C_d; TR = max(H−L, \|H−C₋₁\|, \|L−C₋₁\|) | `signals.py::atr` | OHLC | 15 bars | backtest bucket | ≥ 0 |
| 16 | Gap up/down | O_d / C_{d−1} − 1 | `signals.py::gap_pct` | O, C | 1 | ≥ +3% / ≤ −3% | ℝ |
| 17 | Breakout (daily) | C_d > max(H 20 phiên trước) / C_d < min(L 20 phiên trước) | `signals.py::daily_signals` | OHLC | 20 | boolean | bool |
| 18 | Consolidation | (max H − min L của 10 phiên **trước d**)/ATR14 ≤ 2.5 | `signals.py::daily_signals` | OHLC | 10 + 15 | 2.5 ATR | bool + tỷ lệ |
| 19 | Slot RVOL (intraday) | V_bar / mean(V cùng khung ET, ≤ 20 phiên trước), cần ≥ 10 mẫu | `indicators.py::intraday_slot_rvol` | 5-min | 20 phiên | alert ≥ 3 | ≥ 0 |
| 20 | Volume spike (intraday) | V_bar / mean(V ≤ 12 bar trước cùng phiên), cần ≥ 6 | `indicators.py::volume_spike` | 5-min | 12 bar | alert ≥ 2 | ≥ 0 |
| 21 | VWAP (intraday, backend) | Σ(TP × V)/ΣV trong phiên; `price_vs_vwap` = P/VWAP − 1 | `signals.py::vwap` | 5-min | phiên | — | USD |
| 22 | Composite score | §10 | `signals.py::score` | các mục trên | — | — | [0, 100] |
| — | EMA, RSI, MACD | ⬜ **không triển khai** | — | — | — | — | — |
| — | Support/Resistance (mức giá) | ⬜ không có. Chỉ có max/min 20 phiên trong breakout | — | — | — | — | — |
| — | Relative strength vs thị trường/QQQ | ⬜ không có. Backtest có cột "excess vs all-eligible" nhưng không có benchmark ETF | — | — | — | — | — |
| — | Volatility (realized σ) | ⬜ không có riêng; chỉ dùng ATR14% | — | — | — | — | — |

Ghi chú về hai cách tính VWAP: overlay VWAP trên chart Android (`core/ChartMath.kt::Overlays.sessionVwap`) dùng **trường `vwap` của từng bar do Alpaca trả về**, gia quyền theo volume. Backend dùng typical price. Hai cách cho kết quả gần nhau nhưng **không giống hệt** (§24).

### 9.2 Ý nghĩa, rủi ro tín hiệu giả và vai trò
| Chỉ báo | Ý nghĩa / cách đọc | Tín hiệu giả khi… | Không đáng tin khi… | Ranking | Alert | Mua/bán | Kiểm thử |
|---|---|---|---|---|---|---|---|
| Change | Mức biến động đã xảy ra | tin tức một lần, split chưa điều chỉnh | giá < $2, thanh khoản thấp | Score 15 điểm; tie-break candidate | — | ⬜ | unit test |
| RVOL | Volume hôm nay so với bình thường | earnings, index rebalance, quad witching, phiên đóng sớm (volume thấp) | baseline có halt (→ None), mã mới | Xếp hạng candidate chính; score 25 điểm | daily | ⬜ | unit test |
| avg20 | Thanh khoản điển hình | — | mã mới | Eligibility | — | — | unit test |
| Volume z | Mức "bất thường" về thống kê | phân phối volume lệch phải (z cao là thường gặp) | volume rất ổn định (σ ≈ 0 → None) | Score 10 | — | ⬜ | unit test |
| Volume accel | Volume tăng dần 3 ngày | một ngày đột biến kéo trung bình 3 ngày | — | Score 10 | — | ⬜ | unit test |
| Dollar volume | Khả năng vào/ra lệnh | — | — | Score 5 (≥ $5M) | — | ⬜ | unit test |
| **Buy/sell pressure (ước lượng)** | Vị trí giá đóng cửa trong biên độ ngày. **Không phải** khối lượng mua/bán thật, **không phải** order flow | đóng cửa ở đỉnh do vài lệnh cuối phiên | biên độ rất nhỏ | Score 10 (theo hướng) | — | ⬜ | unit test |
| CMF20 | Dòng tiền "ước lượng" 20 ngày từ OHLCV | gap lớn (CMF bỏ qua gap) | ít bar, volume thất thường | Score 10 (theo hướng) | — | ⬜ | unit test |
| MFI14 | "RSI có volume"; > 80 quá mua, < 20 quá bán | xu hướng mạnh giữ MFI cao lâu | volume thấp | Không | — | ⬜ (chỉ hiển thị) | unit test |
| A/D | Tích luỹ/phân phối trong phiên | — | ít bar đầu phiên | Không | — | ⬜ | unit test |
| ROC5 / Momentum 15m | Đà giá ngắn hạn | đảo chiều sau tin | — | Không (chỉ hiển thị/sort) | — | ⬜ | unit test |
| Price accel | Đà đang tăng tốc | mean reversion | — | Không | — | ⬜ | unit test |
| SMA20 trend | Trên/dưới trung bình 20 ngày | sideway | — | Không | — | ⬜ | unit test |
| Extension (ATR) | Giá đã "kéo" xa trung bình bao nhiêu lần biến động; ≥ 3 nghĩa là nguy cơ mua đuổi | **Sau tích luỹ chặt, ATR rất nhỏ nên breakout sạch cũng ≥ 3** (§26, kịch bản #2) | ATR nhỏ hoặc mã mới | Không (chỉ thông tin) | — | Cảnh báo "Stretched" trên app | unit test; backtest đo `overextended_up` |
| ATR14% | Biến động trung bình | — | sau split | Không | — | ⬜ (có thể dùng cho stop tham chiếu) | unit test |
| Gap | Khoảng trống qua đêm | split, tin | — | Không | — | ⬜ | unit test |
| Breakout | Đóng cửa vượt đỉnh/đáy 20 phiên | **failed breakout** (không có xác nhận phiên sau) | thanh khoản thấp | Score 15 (theo hướng) | — | ⬜ | unit test |
| Consolidation | Đi ngang chặt trước d | ATR lớn làm tỷ lệ nhỏ | — | Không | — | ⬜ | unit test |
| Slot RVOL | Volume khung giờ so với bình thường cùng giờ | phiên đóng sớm, ngày lễ, ngày đáo hạn | < 10 mẫu → None | Xếp hạng intraday | **intraday** | ⬜ | unit test, ⏳ live |
| Spike | Đột biến so với các bar ngay trước | đầu phiên (ít bar), block trade | < 6 bar → None | Không | **intraday** | ⬜ | unit test, ⏳ |
| VWAP | Giá trung bình theo volume trong phiên | — | đầu phiên | Không | — | ⬜ | unit test |
| Composite score | §10 | §10 | §10 | Ranking phụ | — | ⬜ **không phải xác suất** | unit test |

## 10. COMPOSITE SCORE AND RANKING MODEL
Code: `scanner/signals.py::score`, `WEIGHTS`, `SCORE_VERSION = "1"`.

### 10.1 Công thức
d = dấu của biến động hôm nay (+1 nếu change ≥ 0, ngược lại −1). clamp(x) = min(1, max(0, x)).

| Thành phần | Điểm tối đa | Công thức | Chuẩn hoá |
|---|---|---|---|
| rvol | 25 | 25 · clamp(RVOL/5) | bão hoà tại RVOL 5 |
| unusual_volume | 10 | 10 · clamp(z/4) | bão hoà tại z 4 |
| move | 15 | 15 · clamp(\|change\|/10%) | **giá trị tuyệt đối**, bão hoà tại 10% |
| close_location | 10 | 10 · clamp((CL·d + 1)/2) | theo hướng |
| breakout | 15 | 15 nếu breakout **cùng hướng** với d | nhị phân |
| volume_acceleration | 10 | 10 · clamp((VA − 1)/2) | bão hoà tại VA 3 |
| money_flow | 10 | 10 · clamp(CMF20·d/0.3) | theo hướng, bão hoà tại 0.3 |
| liquidity | 5 | 5 nếu avg20 dollar volume ≥ $5M | nhị phân |

- **Score** = tổng điểm các thành phần có dữ liệu (0–100), làm tròn 2 chữ số.
- **Missing:** thành phần thiếu tính 0 điểm và giảm `coverage` (tỷ lệ trọng số có dữ liệu). Không có penalty hay bonus khác. Không có ngưỡng score nào được dùng để lọc.
- **Change = None** thì score = None.
- **Daily ranking (candidates):** RVOL, sau đó \|change\|, sau đó symbol. **Không dùng score.**
- **Ranking theo score** (`/api/ranking`): score giảm dần, sau đó symbol. Score None xếp cuối.
- **Intraday ranking:** slot RVOL giảm dần, sau đó symbol. Không có score intraday.

### 10.2 Trả lời các câu hỏi
- **Tại sao 90 điểm?** Gần như mọi thành phần đều bão hoà:
  - RVOL ≥ 5, z ≥ 4, biến động ≥ 10%;
  - đóng cửa sát đỉnh (hoặc sát đáy nếu giảm);
  - breakout 20 ngày cùng hướng;
  - volume tăng dần, CMF mạnh cùng hướng, thanh khoản ≥ $5M.

  Đây là chân dung của một mã **đã** tăng (hoặc giảm) rất mạnh hôm nay.
- **Tại sao 50 điểm?** Thường là RVOL 2–3, biến động 4–6%, có một vài thành phần dòng tiền/đóng cửa, không breakout.
- **Điểm cao có liên quan forward returns không?** **Chưa biết.**
  - Backtest có phần `score_analysis` (IC Spearman theo 1/5/10 ngày, walk-forward 60/40, bảng theo score band) nhưng **chưa chạy trên dữ liệu thật**.
  - ❌ NOT VALIDATED.
- **Kinh nghiệm hay thống kê?** **Hoàn toàn heuristic.** Trọng số do Claude đề xuất ở v0.5.0, không tối ưu và không kiểm định. Đây là điểm cần nói rõ với người dùng.
- **Trùng lặp thông tin?** **Có, đáng kể:**
  - RVOL, z-score và volume acceleration đều đo volume hôm nay so với 20 ngày trước. Ba thành phần này chiếm **45/100 điểm**.
  - Close location và CMF đều dựa trên MFM. Move và breakout cùng phản ánh biến động hôm nay.
  - Backtest có phát hiện cặp tương quan |ρ| ≥ 0.8, nhưng chưa có kết quả.
- **Volume chiếm trọng số quá lớn?** Có: 45 điểm volume + 5 thanh khoản.
- **Điểm cao chỉ phản ánh cổ phiếu đã tăng mạnh?** **Có, theo cấu trúc.** Từ v0.10.0 có cờ `overextended` hiển thị song song, nhưng score không đổi:
  - Move (15) và breakout (15) chỉ có sau khi giá đã chạy.
  - Không có thành phần nào phạt "quá xa SMA20/ATR", "MFI > 80" hay "ROC5 quá lớn".
  - Kịch bản synthetic #3 (§26): mã đã tăng ~44% trong 5 phiên và +12% hôm nay đạt **92.47**, cao nhất.
- **Không phân biệt hướng:** một mã giảm 10% với volume lớn cũng có thể đạt 80–90 điểm. Trường `direction` có trả về, nhưng UI không tách bảng tăng/giảm.

### 10.3 Ví dụ tính từng bước (SYNTHETIC, kịch bản #2 "breakout" ở §26; chạy qua code production `metrics_for_session`)
Đầu vào tính được: RVOL 4.406, z 49.43, change +7.26%, CL 0.769, breakout_up = true, VA 2.134, CMF20 0.1767, avg20 $ volume $24.7M; d = +1.

| Thành phần | Phép tính | Điểm |
|---|---|---|
| rvol | 25 · min(1, 4.406/5 = 0.881) | 22.03 |
| unusual_volume | 10 · min(1, 49.43/4) | 10.00 |
| move | 15 · min(1, 0.0726/0.10 = 0.726) | 10.89 |
| close_location | 10 · (0.769 + 1)/2 = 0.885 | 8.85 |
| breakout | breakout_up cùng hướng tăng | 15.00 |
| volume_acceleration | 10 · (2.134 − 1)/2 = 0.567 | 5.67 |
| money_flow | 10 · 0.1767/0.3 = 0.589 | 5.89 |
| liquidity | $24.7M ≥ $5M | 5.00 |
| **Tổng** | coverage 1.0 | **83.33** |

**Composite score không phải xác suất thành công.** Nó là một thứ hạng "mức độ hoạt động bất thường hôm nay".

## PHỤ LỤC

### Phụ lục A. Database schema (migrations, không có dữ liệu)

`scanner/migrations/0001_initial.sql`
```sql
-- additive: true
-- Initial V2 schema. All timestamps are UTC ISO-8601 ('YYYY-MM-DDTHH:MM:SSZ'); session_date is America/New_York date.
CREATE TABLE IF NOT EXISTS symbols (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    exchange TEXT NOT NULL DEFAULT 'NASDAQ',
    market_category TEXT,
    is_test INTEGER NOT NULL DEFAULT 0,
    is_etf INTEGER NOT NULL DEFAULT 0,
    financial_status TEXT,
    round_lot INTEGER,
    is_common INTEGER NOT NULL DEFAULT 0,
    classification TEXT NOT NULL DEFAULT 'unclassified',
    classification_reason TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_symbols_active_common ON symbols(active, is_common);

CREATE TABLE IF NOT EXISTS symbol_archive (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    archived_at TEXT NOT NULL,
    reason TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_symbol_archive_symbol ON symbol_archive(symbol);

CREATE TABLE IF NOT EXISTS bars (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL CHECK (timeframe IN ('1Day', '5Min')),
    ts TEXT NOT NULL,
    session_date TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    vwap REAL,
    trade_count INTEGER,
    feed TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    PRIMARY KEY (symbol, timeframe, ts)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_bars_tf_session ON bars(timeframe, session_date);

CREATE TABLE IF NOT EXISTS scan_state (
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    last_ts TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    failures INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (symbol, timeframe)
);

CREATE TABLE IF NOT EXISTS intraday_state (
    symbol TEXT PRIMARY KEY,
    rank INTEGER NOT NULL,
    session_date TEXT NOT NULL,
    selected_at TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS scan_runs (
    run_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    session_date TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    feed TEXT NOT NULL,
    realtime INTEGER NOT NULL DEFAULT 0,
    data_through TEXT,
    stats_json TEXT
);

CREATE TABLE IF NOT EXISTS scan_results (
    run_id TEXT NOT NULL REFERENCES scan_runs(run_id),
    symbol TEXT NOT NULL,
    rank INTEGER,
    is_candidate INTEGER NOT NULL,
    eligible INTEGER NOT NULL,
    price REAL,
    volume INTEGER,
    rvol REAL,
    change_pct REAL,
    avg20_volume REAL,
    metrics_json TEXT NOT NULL,
    PRIMARY KEY (run_id, symbol)
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    session_date TEXT NOT NULL,
    bar_ts TEXT NOT NULL,
    score REAL,
    feed TEXT NOT NULL,
    realtime INTEGER NOT NULL DEFAULT 0,
    quality TEXT NOT NULL DEFAULT 'normal',
    suppressed INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS ix_alerts_created ON alerts(created_at);
CREATE INDEX IF NOT EXISTS ix_alerts_symbol ON alerts(symbol);

CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY,
    note TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS worker_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    worker TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    message TEXT
);
CREATE INDEX IF NOT EXISTS ix_worker_runs_worker ON worker_runs(worker, started_at);

CREATE TABLE IF NOT EXISTS calendar_overrides (
    session_date TEXT PRIMARY KEY,
    open_et TEXT,
    close_et TEXT,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    schema_version INTEGER NOT NULL,
    integrity_ok INTEGER NOT NULL,
    uploaded INTEGER NOT NULL DEFAULT 0,
    remote_object TEXT
);
```

`scanner/migrations/0002_backtest_runs.sql`
```sql
-- additive: true
-- Phase 5A: versioned backtest results (config + full report). New table only; v0.5.x code ignores it,
-- so a code-only rollback stays possible.
CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    config_key TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL,
    seconds REAL,
    report_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_backtest_runs_created ON backtest_runs(created_at);
```

### Phụ lục B. API specification (v0.10.0, không đổi so với v0.9.0)
Mọi route `/api/*` cần header `Authorization: Bearer <token>`; thiếu hoặc sai token trả 401; server chưa cấu hình token trả 503. Mọi GET hỗ trợ `ETag` / `If-None-Match` → 304. Không có route giao dịch.

| Method | Path | Tham số | Trả về |
|---|---|---|---|
| GET | `/healthz` | — (công khai) | `{"status":"ok"|"degraded"}` |
| GET | `/api/status` | — | version, schema, counts, workers, last backup, freshness |
| GET | `/api/market` | — | trạng thái thị trường (state, day_type, early_close, open/close/next_open UTC), độ tươi dữ liệu, feed, delay, version |
| GET | `/api/candidates` | `date=YYYY-MM-DD`, `include_eligible` | daily run + candidate rows (metrics_json) |
| GET | `/api/ranking` | `date`, `limit` ≤ 500, `offset` ≤ 5000 | eligible rows đã lưu, xếp theo composite score, `score_rank` |
| GET | `/api/intraday` | — | intraday run + tracked + rows |
| GET | `/api/symbols` | `q` (1–40), `limit` ≤ 50 | tìm theo symbol/tên |
| GET | `/api/symbols/{symbol}/bars` | `timeframe=1Day|5Min`, `limit` ≤ 2000 | meta + bars (cũ → mới) |
| GET | `/api/alerts` | `symbol`, `kind`, `quality`, `include_suppressed`, `limit` ≤ 1000 | alerts mới nhất trước |
| POST | `/api/alerts/{id}/suppress` | body `{"suppressed": bool}` | ẩn/hiện (không xoá) |
| GET/POST/DELETE | `/api/watchlist`, `/api/watchlist/{symbol}` | body `{"symbol","note"}` | watchlist |
| GET | `/api/evaluation` | — | báo cáo signal evaluation mới nhất |
| GET | `/api/backtest` | `section` | báo cáo backtest mới nhất |
| GET | `/api/backtest/runs` | — | 20 run gần nhất (config, status, thời gian) |
| GET | `/api/app/latest` | — | metadata bản Android mới nhất (từ `scanner/app_release.json`) |
| WS | `/ws` | tin nhắn đầu `{"token": "..."}` | snapshot mỗi 30 s |
| GET | `/` | — | Web Dashboard (static) |

### Phụ lục H. Cấu hình ranking hiện tại (không có secrets)
```text
WEIGHTS = rvol 25, unusual_volume 10, move 15, close_location 10, breakout 15, volume_acceleration 10, money_flow 10, liquidity 5 (SCORE_VERSION 1)
LIQUID_DOLLAR_VOLUME = 5,000,000 USD; BASELINE = 20; ATR_PERIOD = 14; CONSOLIDATION_LOOKBACK = 10 (range/ATR <= 2.5)
SCAN_PRICE_MIN 1.0, SCAN_PRICE_MAX 100.0, SCAN_VOLUME_MIN 500000, SCAN_RVOL_MIN 1.5, SCAN_ABS_MOVE_MIN 0.03, SCAN_AVG20_VOLUME_MIN 100000, SCAN_BASELINE_SESSIONS 20
ELIG_PRICE_MIN 1.0, ELIG_AVG20_VOLUME_MIN 100000, INCLUDE_ADR false
INTRADAY_TOP_N 10, INTRADAY_CADENCE_MINUTES 15, INTRADAY_RVOL_ALERT 3.0, INTRADAY_SPIKE_ALERT 2.0, INTRADAY_ALERT_COOLDOWN_MIN 30, slot min samples 10, slot lookback 20 sessions, spike lookback 12 bars
FEED sip, FEED_DELAY_MINUTES 20, daily cap 365 days, intraday cap 60 days (initial 45)
BacktestConfig: cost_bps 10, slippage_bps 5 per side, top_n 5, hold 5, in_sample_fraction 0.6, horizons 1/2/3/5/10/20
```
