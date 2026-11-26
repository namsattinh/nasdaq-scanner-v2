# NASDAQ Scanner V2 — Consolidated AI Review Package

*File duy nhất, tự đầy đủ, để một AI độc lập review mà không cần truy cập repository riêng tư. Gồm toàn bộ 28 mục và các phụ lục nguyên văn.*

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


**Mục lục:** §1 · §2 · §3 · §4 · §5 · §6 · §7 · §8 · §9 · §10 · §11 · §12 · §13 · §14 · §15 · §16 · §17 · §18 · §19 · §20 · §21 · §22 · §23 · §24 · §25 · §26 · §27 · §28 · Phụ lục

## 1. EXECUTIVE SUMMARY

### 1.1 Mục tiêu hệ thống
NASDAQ Scanner V2 là một **hệ thống hỗ trợ phân tích** cá nhân. Hệ thống:
- quét toàn bộ cổ phiếu phổ thông niêm yết trên NASDAQ mỗi ngày;
- xếp hạng các mã có hoạt động khối lượng/giá bất thường;
- theo dõi trong phiên tối đa 10 mã;
- tạo cảnh báo và đánh giá lại tín hiệu trên dữ liệu lịch sử.

Hệ thống **không** tự động giao dịch, **không** có chức năng đặt lệnh và **không** cam kết lợi nhuận. Hạ tầng bổ sung có mục tiêu chi phí $0.

### 1.2 Phiên bản và trạng thái production (thời điểm audit)
| Thành phần | Phiên bản | Trạng thái | Bằng chứng |
|---|---|---|---|
| Backend (FastAPI + workers) | **v0.10.0** (v0.9.0 được giữ để rollback) | ✅ LIVE | Verify run 45805057487 (2026-11-26 10:51 UTC): `current=v0.10.0`, `previous=v0.9.0`, `integrity_ok=true`, `problems=[]` |
| Web Dashboard | Đi kèm backend v0.10.0 (`scanner/static/`) | ✅ LIVE | https://nst-nasdaq-scanner.duckdns.org (cần token) |
| Android App | **0.5.0** (versionCode 500) | ✅ LIVE: đã cài trên điện thoại thật; chủ sở hữu xác nhận chạy tốt | Release `android-v0.5.0`. Thông báo nền chưa được xác nhận trên máy thật |
| Database schema | v2 (migration 0001 + 0002) | ✅ | `schema_version: 2` |
| Daily collector + daily scan | v0.1.x logic, đã chạy 1 lần thật (phiên 25/11/2026) | ✅ LIVE | 3,160 mã yêu cầu / 3,160 OK / 0 lỗi |
| Intraday scanner | Có code từ v0.1.0 | ⏳ PENDING-LIVE: **chưa chạy lần nào trên production** (`intraday.last_run = null`). Phiên thật đầu tiên là 27/11/2026 (đóng cửa sớm 13:00 ET) | Verify log |
| Signal evaluation (hàng tuần) | v0.3.0+ | 🟨 CODE-ONLY: chưa có lần chạy production | Các bản ≥ v0.2.0 được deploy *sau* lần daily scan duy nhất |
| Backtesting engine (hàng tuần) | v0.7.0+ | 🟨 CODE-ONLY: **chưa có kết quả production** | như trên |
| Backup cục bộ + off-VM + restore drill | v0.4.0+ | ✅ LIVE | backup 33.4 MB (gz) lúc 10:44 UTC, `uploaded=true`, `restore_drill.ok=true` |

### 1.3 Các phase
| Phase | Nội dung | Trạng thái |
|---|---|---|
| MVP (M1–M3) | Universe, collector SIP, daily/intraday scanner, API, web, CI/CD, deploy | ✅ Hoàn thành; intraday ⏳ |
| Phase 3–4 | App Android, chỉ báo nâng cao, composite score, ranking | ✅ Hoàn thành |
| Phase 5 (A: backtesting; B: app/web chuyên nghiệp; Release A/B/C) | ✅ Code hoàn thành và đã deploy. Kết quả backtest thật ❌ chưa có |
| Phase 6 (AI/ML) | ⬜ Chưa bắt đầu; chưa đủ dữ liệu (xem §22) |

### 1.4 Quy mô chức năng
Kiểm kê theo bảng Feature Gap Matrix (§23, 60 nhóm chức năng):
- **40 đã triển khai** (v0.10.0), gồm:
  - 15 đã chạy thật và được xác nhận vận hành;
  - 15 đang chạy nhưng hiệu quả đầu tư **chưa kiểm định** (gồm cờ overextended mới);
  - 7 chưa kiểm chứng thực tế (intraday, thông báo nền…);
  - 3 có code nhưng chưa có kết quả production (evaluation, backtest, DR drill).
- **19 chưa triển khai**: chủ yếu là hỗ trợ quyết định mua/bán, quản lý rủi ro và bối cảnh thị trường.
- **1** vấn đề pháp lý mở: giấy phép dữ liệu Alpaca.

Kiểm thử phần mềm: **179 test backend** và **32 unit test Android core** đều pass. Android lint/build pass trong CI. Các test này chỉ chứng minh phần mềm chạy đúng logic, **không** chứng minh tín hiệu có khả năng dự báo.

### 1.5 Điểm mạnh nhất
1. **Kỷ luật dữ liệu**:
   - dùng SIP, không bao giờ âm thầm chuyển sang IEX;
   - không ingest bar chưa hoàn thành (cắt tại now − 20 phút);
   - lịch giao dịch có ngày lễ, đóng cửa sớm, DST;
   - thiếu dữ liệu trả `None`, không trả 0;
   - code tính chỉ báo point-in-time dùng chung cho scanner live, evaluation và backtest.
2. **Vận hành ổn định trên 1 GB RAM**:
   - peak đo trong cgroup thật: API 77.5 MB, daily (scan + evaluation + backtest) 85.5 MB, 0 OOM;
   - có backup, restore drill tự động, rollback đã diễn tập, deploy có kiểm tra SHA256.
3. **Minh bạch**:
   - composite score trả về từng thành phần;
   - mọi màn hình ghi rõ "SIP delayed, không realtime";
   - buy/sell pressure được ghi là **ước lượng** từ OHLC.
4. **Backtesting engine có thiết kế đúng hướng**:
   - vào lệnh ở giá open phiên sau;
   - có chi phí và slippage;
   - MFE/MAE, Wilson CI, walk-forward;
   - tách riêng signal evaluation và strategy backtest.

### 1.6 Điểm yếu lớn nhất
1. **Chưa có bằng chứng thống kê nào** rằng bất kỳ tín hiệu hay điểm số nào dự báo được lợi nhuận. Backtest chưa chạy trên dữ liệu thật. Toàn bộ trạng thái hiệu quả: ❌ NOT VALIDATED.
2. **Hệ thống phát hiện "đã xảy ra", không phải "sắp xảy ra"**:
   - điều kiện candidate cần |biến động| ≥ 3% và RVOL ≥ 1.5 *trong ngày đã đóng cửa*;
   - composite score thưởng cho mức tăng đã có (move, breakout, money flow);
   - trong thử nghiệm synthetic (§26), kịch bản "đã tăng quá cao, nguy cơ mua đuổi" đạt **92.5/100**, điểm cao nhất; kịch bản "tích luỹ sớm" chỉ đạt 36 và **không** được chọn làm candidate.
3. **Không có mô hình hỗ trợ quyết định**: không có trạng thái WATCH/BUY SETUP/EXIT/AVOID, không có điều kiện vô hiệu tín hiệu, không có tham chiếu stop/risk-reward.
4. **Composite score không phân biệt hướng**: một cổ phiếu giảm mạnh có thể xếp hạng ngang cổ phiếu tăng mạnh. Daily candidates xếp theo RVOL, nên mã penny/thanh khoản thấp với RVOL rất cao có thể đứng đầu.
5. **Intraday chỉ theo dõi 10 mã** chọn từ hôm trước. Mã bất ngờ tăng mạnh trong phiên sẽ bị bỏ sót hoàn toàn. Độ trễ ước tính từ lúc hình thành tín hiệu đến lúc tới điện thoại là **≥ 20–50 phút**. Từ v0.10.0 độ trễ được ghi trên từng alert, nên sẽ có số đo thật sau phiên đầu tiên.
   - *(Đã sửa ở v0.10.0)*: trước đây mỗi lần chạy chỉ xét nến 5 phút mới nhất, bỏ qua 2/3 số nến. Nay hệ thống xét mọi nến mới.
6. **Thiếu bối cảnh**: không có QQQ/SPY, không có relative strength so với thị trường, không có lịch earnings, tin tức hay sector.

### 1.7 Giới hạn quan trọng
- **Dữ liệu**:
  - Alpaca Basic, SIP **lịch sử** với độ trễ ≥ 20 phút, không realtime;
  - không có order flow, bid/ask hay spread;
  - giá chưa điều chỉnh split; backtest loại bỏ các cửa sổ "giống split".
- **Lịch sử ngắn**: ~1 năm daily (giới hạn 365 ngày), tối đa 60 ngày 5-phút. Phải có ≥ 6–12 tháng kết quả point-in-time mới đánh giá out-of-sample được đáng tin.
- **Giấy phép dữ liệu Alpaca**: chủ sở hữu tự xác nhận (`licence-confirm`) ngày 26/11/2026. Claude **không** đọc được Market Data Agreement nên **chưa xác minh độc lập** (§5).
- **Hạ tầng**:
  - VM E2.1.Micro: 1/8 OCPU baseline, 1 GB RAM;
  - tài khoản Oracle đang ở loại *Promo* (trial). VM là Always Free, nhưng rủi ro thu hồi VM nhàn rỗi là có thật (§4).

### 1.8 Mức độ sẵn sàng hỗ trợ quyết định đầu tư
| Khía cạnh | Mức độ |
|---|---|
| Công cụ sàng lọc "mã nào đang có hoạt động bất thường hôm nay" | **Dùng được** (với dữ liệu delayed) |
| Phát hiện sớm trước khi giá tăng | **Chưa sẵn sàng**: thiết kế hiện tại thiên về xác nhận sau sự kiện |
| Phân biệt tín hiệu thật/giả | **Chưa có**: chưa có kiểm định, chưa có bộ lọc rủi ro |
| Gợi ý mua/chờ/bán/tránh | **Chưa có** |
| Quản lý rủi ro | **Rất hạn chế**: chỉ có nhãn chất lượng alert (low_price, low_liquidity) và ATR hiển thị |

**Kết luận:** hiện tại hệ thống là một **screener hoạt động bất thường có nền tảng kỹ thuật tốt**, chưa phải công cụ ra quyết định. **Không nên dùng điểm số hay danh sách candidate làm căn cứ mua.**

### 1.9 Việc phải làm trước khi tin vào tín hiệu (tóm tắt, chi tiết ở §25)
1. **P0**: chạy backtest trên dữ liệu thật và công bố kết quả theo score band, signal và holding period, có chi phí. Lưu **point-in-time snapshot** các tín hiệu hằng ngày để có out-of-sample thật về sau.
2. **P0**:
   - tách score thành hai hướng (bullish/bearish);
   - cờ "overextended" **đã có từ v0.10.0**, nhưng mới chỉ để thông tin và **ngưỡng 3 ATR cần hiệu chỉnh**: trong thử nghiệm synthetic nó cũng gắn cờ một breakout sạch sau giai đoạn tích luỹ, vì ATR lúc đó rất nhỏ (§26).
3. **P0**: kiểm chứng intraday trong phiên thật (phiên đầu: 27/11/2026). Đo độ trễ đầu-cuối; phần đo ở backend đã có từ v0.10.0.
4. **P1**:
   - thêm benchmark QQQ/SPY và relative strength;
   - thêm trạng thái phân tích (EARLY WATCH → CONFIRMED SETUP → EXTENDED → EXIT REVIEW / AVOID), mỗi trạng thái có điều kiện vô hiệu;
   - thêm tham chiếu rủi ro dựa trên ATR.
5. **P1**: mở rộng intraday sang một bộ lọc rộng hơn (snapshot nhiều mã) nếu Alpaca Basic cho phép trong giới hạn rate.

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

## 11. EARLY OPPORTUNITY DETECTION

**Nguyên tắc:** khối lượng lớn **không** được coi là bằng chứng tổ chức lớn đang mua. OHLCV không cho biết ai mua, ai bán.

| Tình huống | Hỗ trợ? | Logic hiện có | Dữ liệu cần | Độ trễ | Hạn chế | Backtest được? | Đề xuất |
|---|---|---|---|---|---|---|---|
| Quiet accumulation | ⬜ (gián tiếp) | Không có quy tắc. Các mảnh rời: CMF20 > 0, volume accel, consolidation. **Bị loại khỏi candidate** do \|move\| < 3% | daily OHLCV (đã có) | sau đóng cửa | Kịch bản #1 (§26): score 36, không là candidate | Có | Thêm "accumulation watch": CMF20 > 0.1 và A/D 20 ngày tăng, volume 5d/20d > 1.2, range/ATR ≤ 2.5, \|move\| < 3%, giá > SMA50 |
| Early volume expansion | 🟦 một phần | z-score, RVOL, volume accel; nhưng candidate cần move ≥ 3% | daily | sau đóng cửa | Không tách "volume lên trước giá" | Có | Rule riêng: RVOL ≥ 2 và \|move\| < 2% |
| Volume accel before price breakout | ⬜ | Có VA và breakout riêng lẻ, không có quan hệ thời gian | daily | — | — | Có | Đếm số phiên VA > 1.5 trong 5 phiên trước breakout |
| Consolidation with rising volume | 🟦 một phần | `consolidating` (10 phiên range/ATR ≤ 2.5) + VA; flag `after_consolidation` trong backtest | daily | — | Ngưỡng 2.5 chưa kiểm định | Có | Kết hợp thành setup, rồi backtest |
| Volatility contraction | ⬜ | Không có ATR ngắn/dài, Bollinger width | daily | — | — | Có | ATR5/ATR20 < 0.7 hoặc BB width percentile |
| Price compression | ⬜ | Gần với consolidation | daily | — | — | Có | NR7/inside bars |
| Breakout preparation | ⬜ | — | daily | — | — | Có | Giá trong 3% dưới đỉnh 20/50 ngày + contraction |
| Confirmed breakout | 🟦 một phần | `breakout_up` = close > max high 20 phiên. **Không** có xác nhận phiên sau | daily | sau đóng cửa | Breakout 1 ngày dễ thất bại | Có | Xác nhận: phiên sau đóng cửa vẫn > mức breakout, volume ≥ 1.2× |
| Failed breakout | ⬜ | — | daily | — | — | Có | Đóng cửa lại dưới mức breakout trong 1–3 phiên |
| Relative strength vs market | ⬜ | Không có benchmark | QQQ/SPY daily (lấy được qua Alpaca SIP, cùng gói) | — | — | Có | RS = ROC20(mã) − ROC20(QQQ); percentile trong universe |
| Pullback after breakout | ⬜ | — | daily | — | — | Có | Retest mức breakout ± 0.5 ATR, volume thấp |
| VWAP reclaim | ⬜ | Có VWAP và `price_vs_vwap`, không có logic "reclaim" | 5-min (chỉ top 10) | 20–50′ | Universe nhỏ | Hạn chế (chỉ 60 ngày intraday) | Cờ: dưới VWAP → trên VWAP với spike |
| Trend continuation | ⬜ | trend vs SMA20 | daily | — | — | Có | SMA20 > SMA50, higher lows |
| Momentum exhaustion | ⬜ | MFI ≥ 80 chỉ hiển thị | daily | — | — | Có | MFI > 85 + ROC5 > 3 ATR + volume giảm |
| Overextended price | 🟦 **v0.10.0: cờ thông tin** | `extension_atr = (C − SMA20)/ATR14`; ≥ 3 thì gắn nhãn "Stretched" trên app. Score **vẫn thưởng** mã đã tăng mạnh (kịch bản #3 vẫn 92.5 điểm) | daily | sau đóng cửa | Ngưỡng 3 ATR bắt cả breakout sạch sau tích luỹ chặt (kịch bản #2: 4.4 ATR) | Có (flag `overextended_up` trong backtest) | Hiệu chỉnh ngưỡng theo backtest; kết hợp ROC5/ATR, MFI; ATR dài hơn (ATR50) |
| Distribution | 🟦 một phần | close location ≤ −0.5 + volume cao (flag `sell_pressure_est`), CMF âm | daily | — | Không có logic gộp | Có | Ngày volume cao đóng cửa yếu ≥ 3 lần/10 phiên |
| Pump-and-dump risk | ⬜ | Chỉ nhãn `low_price` (< $2) và `low_liquidity` cho alert | daily + (lý tưởng) tin tức, float | — | Không có float/share count | Một phần | Cờ: giá < $5, dollar vol < $2M, RVOL > 10, move > 30%, gap > 20% |

**Kết luận:**
- Hệ thống hiện tại phát hiện **hoạt động bất thường đã xảy ra**, không phát hiện **cơ hội sớm**.
- Phần lớn tình huống "sớm" đều làm được với dữ liệu daily hiện có. Chúng cần **logic mới** và **backtest trước khi dùng**.

## 12. BUY, WAIT, HOLD, SELL AND AVOID DECISION SUPPORT

**Trạng thái:** ⬜ **Không có mô hình hỗ trợ quyết định.** Hệ thống chỉ có:
- danh sách candidate;
- composite score;
- các cờ tín hiệu;
- alert volume.

Không có trạng thái nào trong danh sách yêu cầu được triển khai.

| Trạng thái | Có? | Ghi chú / có thể làm với dữ liệu hiện tại? |
|---|---|---|
| EARLY WATCH | ⬜ | Làm được (accumulation/contraction rules, §11) |
| WATCH | ⬜ | Gần nhất hiện có: "daily candidate" |
| WAIT FOR CONFIRMATION | ⬜ | Làm được (breakout chưa xác nhận) |
| POTENTIAL BUY SETUP | ⬜ | Làm được, cần kiểm định |
| CONFIRMED BUY SETUP | ⬜ | Làm được (xác nhận phiên sau), cần kiểm định |
| HOLD / MONITOR | ⬜ | Cần biết người dùng đang nắm mã nào (watchlist có thể dùng làm proxy) |
| TAKE-PROFIT REVIEW | ⬜ | Làm được: extension_atr đã có từ v0.10.0, cộng MFI |
| EXIT / SELL REVIEW | ⬜ | Làm được (đóng cửa dưới SMA20, failed breakout, distribution) |
| AVOID | ⬜ | Làm được (pump risk, thanh khoản thấp, overextended) |
| INSUFFICIENT DATA | 🟦 một phần | Hệ thống trả `None` và `coverage`, nhưng không gắn nhãn trạng thái |

**Khả năng phân biệt các tình huống:**

| Tình huống | Hiện tại |
|---|---|
| Sắp hình thành cơ hội | ⬜ |
| Đang breakout | 🟦 có cờ `breakout_up` (chưa xác nhận) |
| Đã tăng quá cao | 🟦 cờ `overextended_up` (v0.10.0, chỉ thông tin, chưa kiểm định); score vẫn thưởng |
| Đang mất động lượng | ⬜ (có price_acceleration, chưa có logic) |
| Tín hiệu phân phối | 🟦 rời rạc (CL, CMF) |
| Nguy cơ đảo chiều | ⬜ |

**Đề xuất thiết kế** (§25, P1):
- một **state machine** tính sau mỗi daily scan;
- mỗi trạng thái có điều kiện vào, điều kiện **vô hiệu** (invalidation), yêu cầu độ tươi dữ liệu và nhãn "chưa kiểm định" cho tới khi backtest out-of-sample đạt ngưỡng;
- hiển thị **một dòng tóm tắt** cho mỗi mã: trạng thái, lý do chính, rủi ro chính, điều kiện vô hiệu.

Đây là trạng thái hỗ trợ phân tích, **không** phải chỉ thị giao dịch.

## 13. RISK MANAGEMENT CAPABILITIES

| Năng lực | Trạng thái | Có thể làm với dữ liệu hiện tại? |
|---|---|---|
| Liquidity risk | 🟦 eligibility (avg20 ≥ 100k) + 5 điểm score + nhãn `low_liquidity` (alert) + filter dollar volume (app) | Có: thêm cờ rõ ràng |
| Volatility risk | 🟦 ATR14% hiển thị + filter max ATR (app) | Có |
| Gap risk | 🟦 gap_pct hiển thị | Có: tần suất gap lịch sử |
| Spread risk | ⛔ | Cần dữ liệu quote (NBBO). Gói Basic: realtime chỉ IEX; **chưa kiểm tra** quote lịch sử SIP có được phép hay không |
| False breakout risk | ⬜ | Có (thống kê failed breakout theo mã/nhóm) |
| Low-volume risk | 🟦 nhãn `low_liquidity` (bar volume < 5,000) cho alert intraday | Có |
| Overextended price | 🟦 cờ thông tin (v0.10.0) | Hiệu chỉnh ngưỡng |
| Penny stock | 🟦 giá < $1 không eligible; < $2 thì nhãn `low_price` (alert) | Có |
| Pump-and-dump warning | ⬜ | Một phần (không có float, tin tức) |
| Earnings risk | ⛔ với nguồn hiện tại | Cần lịch earnings (§14) |
| Market regime risk | 🟨 chỉ trong backtest (trend 20 phiên của trung bình cổ phiếu eligible) | Có: hiển thị live |
| Sector concentration | ⛔ | Cần phân ngành (không có trong `nasdaqlisted.txt`) |
| Data staleness | ✅ trạng thái "fresh/stale", thời điểm dữ liệu, "delayed SIP" trên mọi màn hình; health-check | — |
| Signal invalidation | ⬜ | Có |
| Stop-loss reference | ⬜ | Có (ví dụ: đáy breakout, C − k·ATR). **Không** giả định khớp đúng giá: gap qua đêm có thể vượt stop |
| ATR-based risk reference | ⬜ (chỉ hiển thị ATR) | Có |
| Support/Resistance reference | ⬜ | Có (đỉnh/đáy 20/50 phiên, pivot) |
| Risk/reward | ⬜ | Có, nhưng mục tiêu giá là giả định |
| Position sizing calculator | ⬜ | Có (người dùng nhập vốn và % rủi ro). **Không** đặt mặc định một mức rủi ro cá nhân |
| Max portfolio exposure / risk per trade / daily loss / drawdown | ⬜ | Cần người dùng nhập danh mục. Ngoài phạm vi screener (không giao dịch) |

## 14. MARKET CONTEXT AND EXTERNAL FACTORS

| Yếu tố | Có? | Mức quan trọng | Nguồn miễn phí, hợp pháp khả dĩ |
|---|---|---|---|
| NASDAQ Composite | ⬜ | Cao | Chỉ số không phải mã giao dịch. Dùng QQQ làm proxy |
| QQQ / SPY | ⬜ | **Cao** | Alpaca SIP daily/5-min (cùng gói Basic; chỉ thêm 2 mã vào collector) |
| Market trend | 🟨 chỉ trong backtest (regime từ trung bình cổ phiếu eligible) | Cao | QQQ SMA50/200 |
| Market breadth | 🟨 gián tiếp (backtest) | Trung bình–cao | Tính từ chính universe: % mã > SMA20/SMA50, A/D line (đã có dữ liệu) |
| Sector performance | ⛔ | Trung bình | Cần phân ngành. Có thể dùng ETF ngành (XLK, SMH, XBI… qua Alpaca, nhưng chúng không phải mã NASDAQ-listed). Map mã → ngành cần nguồn khác (ví dụ SEC SIC code qua EDGAR, miễn phí) |
| Relative strength vs benchmark | ⬜ | **Cao** | Tính từ QQQ |
| Market volatility (VIX) | ⬜ | Trung bình | VIX là chỉ số, không có trong Alpaca stocks. Proxy: ATR/σ của QQQ |
| Earnings calendar | ⬜ | **Cao** (gap risk) | Nguồn miễn phí hạn chế. SEC EDGAR có 8-K sau sự kiện, không có lịch trước. Cần đánh giá giấy phép từng nguồn |
| Company news | ⬜ | Cao | Alpaca có News API (Benzinga). **Chưa kiểm tra** gói Basic có cho phép không |
| Corporate announcements | ⬜ | Trung bình | SEC EDGAR (miễn phí, công khai) |
| Trading halts | ⬜ | Trung bình | Nasdaq Trader halts RSS (công khai; cần kiểm tra điều khoản) |
| Economic calendar | ⬜ | Trung bình | Lịch FOMC/CPI công khai (Fed, BLS) |

**Giới hạn khi chỉ dùng OHLCV + chỉ báo kỹ thuật:**
- Không biết **vì sao** giá/volume thay đổi (tin tức, earnings, pha loãng cổ phần, offering, FDA…).
- Không biết **ai** giao dịch (không có order flow, block, dark pool).
- Không biết **float** hay vốn hoá, nên không đánh giá được rủi ro thao túng.
- Không phân biệt được cổ phiếu mạnh vì nội tại với cổ phiếu chỉ đi theo thị trường.
- Do đó nhiều "tín hiệu" sẽ là phản ứng với sự kiện đã công bố. Tín hiệu đến trễ 20+ phút và sau thị trường.

## 15. BACKTESTING AND STATISTICAL VALIDATION

### 15.1 Trạng thái
| Thành phần | Trạng thái |
|---|---|
| Signal evaluation (`evaluate.py`, v0.3.0) | 🟨 Code + test; **chưa có lần chạy production** |
| Backtest engine (`backtest.py`, v0.7.0; **ENGINE_VERSION "2" từ v0.10.0**) | 🟨 Code + 13 test; **chưa có kết quả trên dữ liệu thật** |
| Lịch chạy | Hằng tuần sau daily scan. Lần đầu dự kiến ở lần daily kế tiếp (26/11 17:35 ET hoặc 27/11), tuỳ việc có phiên mới để scan |
| Dashboards | ✅ Web tab "Backtesting", Android "Backtesting" (0.3.0+). Hiển thị "chưa có kết quả" cho tới khi engine chạy |

### 15.2 Kết quả
**❌ NOT VALIDATED. Không có kết quả trên dữ liệu thật tại thời điểm audit.** Tất cả các chỉ số được yêu cầu chưa có giá trị thật:
- total signals, win rate, average/median return;
- forward returns 1/2/3/5/10/20 ngày, MFE/MAE;
- profit factor, expectancy, drawdown, Sharpe/Sortino;
- benchmark, CI.

Engine **đã tính được** tất cả các chỉ số này (code + test synthetic). Kết quả synthetic **không** được dùng làm bằng chứng.

### 15.3 Phương pháp đã cài đặt (để reviewer kiểm tra)
- **Quyết định:** dùng bars ≤ phiên d, cùng code `metrics_for_session` với scanner live.
- **Vào lệnh:** **open phiên d+1**. Không dùng close phiên d vì scan chạy sau đóng cửa và có độ trễ 20′.
- **Thoát:** close phiên d+h, với h ∈ {1, 2, 3, 5, 10, 20}.
- **Chi phí:**
  - mặc định `cost_bps = 10` (round trip) và `slippage_bps = 5` mỗi chiều;
  - net = gross − (10 + 2×5)/10⁴ = gross − **0.20%**;
  - chưa mô hình hoá spread theo thanh khoản: một mã $1–2 thực tế có thể mất 1–3% khi vào/ra.
- **MFE/MAE:** max(high)/entry − 1 và min(low)/entry − 1 trên d+1..d+h.
- **Thống kê:**
  - n, win rate với **Wilson CI 95%**, mean với CI 95%, median, p10–p90;
  - profit factor, expectancy;
  - excess so với **tất cả mã eligible** (benchmark cross-sectional, **không** phải QQQ).
- **Phân tích theo:**
  - signal flags (20 cờ) và cặp tín hiệu (top 25 với n ≥ 30 ở 5 ngày);
  - score band (0–20, …, 80–100), giá, RVOL, volume, thanh khoản, ATR;
  - regime (trend 20 phiên của trung bình biến động eligible + hướng phiên).
- **Score analysis:**
  - IC Spearman của từng feature và của score với net return 1/5/10 ngày;
  - **walk-forward:** 60% phiên đầu (in-sample) và 40% cuối (out-of-sample) theo thời gian, trên mẫu 10% cố định;
  - tương quan feature, cờ |ρ| ≥ 0.8;
  - **không tự động đổi trọng số**.
- **Strategy backtest:**
  - mua (long) top N = 5 **daily candidates xếp theo composite score**, cohort **không chồng lấn** mỗi `hold` = 5 phiên; không có candidate thì giữ tiền mặt (0%);
  - kết quả: equity curve, total return, max drawdown, Sharpe/Sortino annualised (khi ≥ 8 kỳ);
  - benchmark: trung bình mọi mã eligible cùng phiên;
  - **Engine v2 (v0.10.0):** chỉ mua candidate có biến động **tăng** trong ngày tín hiệu. Engine v1 mua cả mã giảm mạnh, vì score không phân biệt hướng, làm trộn hai giả thuyết momentum và mean reversion; lỗi này đã được sửa. Candidate giảm vẫn được đo trong signal evaluation.
- **Daily vs Intraday:** chỉ daily. **Intraday backtest ⬜** (lịch sử 5-min ≤ 60 ngày, chỉ 10 mã).

### 15.4 Bias và giới hạn
| Rủi ro | Xử lý hiện tại | Còn lại |
|---|---|---|
| Look-ahead | Point-in-time, có test riêng; vào lệnh open d+1 | Thấp |
| Survivorship | Gồm mã đã archive **từ khi bắt đầu thu thập** | Mã huỷ niêm yết trước 11/2025 không có, nên kết quả có thể **lạc quan** |
| Classification | Dùng phân loại hiện tại cho cả quá khứ | Có |
| Split / corporate action | Loại cửa sổ có gap > 45% hoặc gần tỷ lệ split | **Cũng loại các biến động thật cực lớn** (biotech ±50%), nên phân phối bị cắt đuôi và kết quả có thể **sai lệch** (lạc quan hoặc bi quan) |
| Data leakage | Regime chỉ dùng dữ liệu tới phiên d; walk-forward theo thời gian | Thấp |
| Overfitting | Trọng số chưa từng được tối ưu (không overfit). Nhưng ngưỡng MVP là chọn tay | Khi bắt đầu tối ưu sẽ cần pre-registration + OOS |
| Lịch sử ngắn | ~1 năm, sau khi trừ baseline 20 phiên và horizon 20 phiên còn ≈ 210 phiên tín hiệu; OOS ≈ 85 phiên | **Một regime thị trường duy nhất**. CI rộng; nhiều nhóm n < 30 |
| Delayed data | Daily: vào lệnh open d+1 là thực tế. Intraday: không backtest | — |
| Chi phí thực | 0.20% round trip cố định | Thấp hơn thực tế với mã thanh khoản thấp |
| Multiple testing | 20 cờ × 6 horizon × nhiều bucket | Phải điều chỉnh (Bonferroni/FDR). **Chưa có** |

**Phân biệt:**
- *Signal evaluation* hỏi "sau tín hiệu giá đã làm gì", trên mọi sự kiện, không có khái niệm danh mục.
- *Strategy backtest* hỏi "một bộ quy tắc cố định sẽ cho lợi nhuận bao nhiêu", với cohort không chồng lấn và equity curve.

Hai phân tích được tách riêng trong code và báo cáo.

## 16. ANDROID APP — COMPLETE FUNCTION INVENTORY
**App:**
- package `nz.nst.nasdaqscanner`, phiên bản **0.5.0**, minSdk 26 (Android 8.0), targetSdk 35;
- APK ký bằng khoá riêng; chứng chỉ SHA-256 bắt đầu bằng `cab36a68…`, giống ở mọi bản;
- phân phối qua GitHub Releases (`android-vX.Y.Z`).

**Kiến trúc:**
- một Activity (Compose) và `AppViewModel`;
- module `:core` là JVM thuần (API client, model, công thức UI), có unit test;
- chỉ kết nối tới `https://nst-nasdaq-scanner.duckdns.org`; network security config cấm cleartext.

### 16.1 Màn hình
| Màn hình | Mục đích | Thông tin / trường | Nút & thao tác | Bộ lọc | API | Refresh | Giới hạn |
|---|---|---|---|---|---|---|---|
| **Login** | Nhập token | Logo, tên, server URL, ghi chú bảo mật | Sign in (xác thực với server trước khi lưu) | — | `GET /api/market` | — | Token phải ≥ 16 ký tự; lưu AES-GCM trong Android Keystore |
| **Dashboard** | Tổng quan | Trạng thái thị trường (OPEN/PRE-OPEN/CLOSED + lý do lễ/cuối tuần, đóng sớm), đồng hồ NZ và ET, phiên/lần mở kế tiếp, độ tươi dữ liệu (daily, 5-min, computed, fetched, last success), backend version; thống kê scan (scanned/eligible/candidates/intraday); 4 bảng leaders (score, RVOL, z-score, day change); breakout candidates; intraday top 10; alerts (3 mới nhất); watchlist; tóm tắt backtest | Mở scanner/alerts/watchlist/backtest; chạm mã để mở chi tiết; pull-to-refresh | — | market, ranking (500), intraday, alerts, watchlist, evaluation | Tự động 30 s (đổi được 15–300 s), đếm ngược, backoff ×2 tới 5′ khi lỗi; tạm dừng khi app ở nền | Leaders không tách tăng/giảm (bảng score có cả mã giảm) |
| **Scanner** (Daily / Intraday) | Danh sách xếp hạng | Mã, giá, %, volume, RVOL / slot RVOL, spike, vol accel, pressure (ước lượng), momentum, score; hàng mở rộng xem thêm; nhãn tín hiệu, gồm **"⚠ Stretched"** (0.5.0) | Chế độ Daily/Intraday; sort (score, RVOL, change, \|change\|, volume, price, symbol); thêm watchlist nhanh; chart & details | Query, giá min/max, RVOL min, score min, dollar volume min, ATR% max, hướng (tăng/giảm/cả hai), chỉ candidate, breakout, unusual volume, gap, consolidation; lưu **preset** | `/api/ranking`, `/api/intraday` | 30 s | Daily ranking chỉ gồm các mã đã lưu (candidates + top 100 RVOL + top 200 score), không phải toàn bộ 1,835 mã eligible |
| **Stock Detail** | Phân tích một mã | Candlestick + volume; **zoom (pinch, +/−), pan, crosshair** với OHLC/vol/SMA20/VWAP; SMA20; VWAP phiên (5-min); khung 1Day / 5Min; ~20 chỉ báo (§9), gồm **Extension vs SMA20 (ATR)** có giải thích (0.5.0); bảng điểm theo thành phần + coverage; alerts của mã | Watch/unwatch, đổi timeframe | — | `/api/symbols/{s}/bars` (daily 260, 5-min 390), `/api/alerts?symbol=` | khi mở | 5-min chỉ có cho ≤ 10 mã intraday |
| **Watchlist** | Theo dõi | Mã, giá đóng cửa gần nhất, ghi chú | Xoá; chạm mở chi tiết | — | GET/POST/DELETE `/api/watchlist` | 30 s | Dùng chung với web (lưu trên server) |
| **Alerts (Alert Center)** | Trung tâm cảnh báo | Severity (Info/Warning/Critical, tính trên phone), loại, nhãn chất lượng, giờ NZ, slot RVOL / score, đã đọc/chưa đọc; **độ trễ phát hiện** (0.5.0, khi server có ghi) | Mark all read; chạm thì đọc + mở mã; Hide/Unhide (suppress trên server) | Severity, chỉ chưa đọc, hiện mục đã ẩn | `/api/alerts`, `POST /api/alerts/{id}/suppress` | 30 s | Read/unread lưu trên phone (không đồng bộ với web) |
| **Signal Analytics** | Kết quả evaluation hằng tuần | Bảng forward return theo horizon, baseline, score buckets | — | — | `/api/evaluation` | khi mở | Chưa có dữ liệu production |
| **Backtesting** | Kết quả backtest | Bảng candidates theo hold; score band; breakdown theo chiều (signal, score, giá, RVOL, volume, thanh khoản, ATR, regime, combos); phân phối lợi nhuận; strategy vs benchmark; giới hạn; cảnh báo n < 30 | Chọn hold, chọn chiều phân tích | — | `/api/backtest` | 10 phút | Chưa có dữ liệu production |
| **Settings** | Cấu hình | Theme (dark mặc định / light / theo máy); Smart Value Flash (bật/tắt, 300/600/1000 ms); reduce motion; auto refresh + chu kỳ; refresh now / clear cache; **Monitoring & alerts** (bật thông báo, severity tối thiểu, slot-RVOL tối thiểu, watchlist only, daily summary, cooldown 0/15/30/60/120′, quiet hours NZ, critical bypass, sound, vibration, check now, mở kênh Android); kết nối (backend, trạng thái, test connection, sign out); ứng dụng (phiên bản, update check, release notes, backtesting, analytics, about) | — | — | `/api/app/latest` | — | — |
| **About** | Thông tin | Logo, "NASDAQ Scanner — Intelligent Market Analysis", **Designed & Developed by Johnny_Vu**, © năm, version/build/commit/ngày build thật, backend version, update status, nguồn dữ liệu, công nghệ, giới hạn dữ liệu, quyền riêng tư, miễn trừ trách nhiệm | Release notes; Open release page (khi có bản mới) | — | `/api/market`, `/api/app/latest` | — | — |
| **Release notes** | Lịch sử phiên bản | 0.1.0 → 0.5.0 | — | — | (nhúng trong app) | — | — |
| **Search** (dialog) | Tìm mã | symbol, tên, phân loại | Mở chi tiết | — | `/api/symbols?q=` | gõ (debounce) | — |
| **Notifications** (nền) | Cảnh báo khi app đóng | Tiêu đề (mã, loại, slot RVOL), thời gian NZ, "delayed SIP" | Chạm thì mở mã | Theo settings | `/api/alerts?limit=100` | JobScheduler ~15′ (Android có thể trì hoãn) | 🟦 chưa kiểm chứng trên máy thật; không realtime |

### 16.2 Danh mục chức năng
| Chức năng | Trạng thái |
|---|---|
| Login + Keystore, Dashboard, Daily Scanner, Intraday Scanner, Top 10, Stock Details, Candlestick + Volume chart, Technical indicators, Composite score breakdown, Watchlist, Alerts center, Historical analysis (Analytics), Backtesting screen, Search, Advanced filters, Sorting, Saved filters, Auto refresh, Countdown, Smart Value Flash, Settings, About, Update check, Dark/Light mode, Offline handling (giữ dữ liệu cũ, báo "Offline — showing last data", reconnecting/backoff), Error handling (unauthorized thì về login) | ✅ (chủ sở hữu xác nhận app 0.4.0 chạy tốt trên máy thật) |
| Background monitoring, Emergency (Critical) alerts, Notifications, Sound/Vibration channels, Quiet hours | 🟦 code + unit test; **chưa xác nhận nhận thông báo trên máy thật** |
| Push notifications thật (server → phone, FCM) | ⛔/⬜ không dùng: cần Firebase project và khoá service account trên VM. Polling 15 phút thay thế, miễn phí |
| Intraday data thật trong app | ⏳ (intraday chưa chạy ở production) |

### 16.3 Ảnh chụp màn hình
- **Android:** ⬜ Không có ảnh chụp. Claude không build/chạy được app trong sandbox (Google Maven bị chặn; không có emulator), và chưa nhận ảnh từ điện thoại thật. **Không tạo ảnh minh hoạ giả.**
  - Đề nghị: chủ sở hữu chụp 6–8 màn hình (Dashboard, Scanner, Detail, Alerts, Settings, About) và gửi vào repo `docs/review/screenshots/android-*.png`.
- **Web:** ✅ Ảnh thật của Web Dashboard (chụp ở v0.9.0; giao diện web không đổi ở v0.10.0) chụp bằng Chromium headless (Playwright), **dữ liệu SYNTHETIC** (`seed-synthetic`, mã SYNA…SYNH), lưu tại `docs/review/screenshots/web-*.png`:
  - desktop 1280×900: candidates, intraday, alerts, symbol, evaluation, backtest, about;
  - mobile 390×844: candidates, backtest.

## 17. USER INTERFACE AND USER EXPERIENCE AUDIT

| Hạng mục | Đánh giá (trung thực) |
|---|---|
| Thiết kế chuyên nghiệp | Tốt cho một app cá nhân: Material 3, dark mặc định, quy ước màu nhất quán (xanh = tăng, đỏ = giảm, kèm ▲▼), số căn phải |
| Branding / logo / splash | Có logo riêng (cột + kính lúp), adaptive icon, monochrome icon, splash; dòng "Designed & Developed by Johnny_Vu" trong About |
| Điều hướng | 5 tab dưới (Dashboard / Scanner / Watchlist / Alerts / Settings) + back stack; hợp lý |
| Typography / màu | Nhất quán. Màu cảnh báo (vàng) dùng cho "delayed" |
| Mật độ thông tin | **Cao**: dashboard có ~10 khối, detail có ~20 chỉ báo. Phù hợp người có kinh nghiệm, **quá tải với người không chuyên** |
| Đọc hiểu | Tốt về nhãn và đơn vị; chưa có giải thích chỉ báo ngay trong màn hình (tooltip/"?") |
| Chart | Đã có zoom/pan/crosshair (0.4.0). Không có RSI/MACD; không có nhiều khung thời gian (chỉ 1D/5m) |
| Smart Value Flash | Theo key (mã, chỉ số), không nháy khi sort/scroll; có tắt và reduce motion. Tốt |
| Auto refresh | 30 s, countdown, backoff, dừng khi nền. Tốt; không tạo tải lớn cho VM |
| Thông báo | Nhiều tuỳ chỉnh. Cần kiểm chứng thực tế (Doze, OEM battery saver như Xiaomi/Samsung có thể chặn) |
| Accessibility | Có content description cho chart, reduce motion; **chưa kiểm tra** TalkBack, font lớn, tương phản |
| Màn hình nhỏ | Chưa kiểm tra có hệ thống; bảng nhiều cột có thể chật |

**Câu hỏi "10 giây":**

| Câu hỏi | Trả lời hiện tại |
|---|---|
| Biết mã nào đáng quan tâm nhất? | **Một phần.** Có bảng "Composite score leaders" (trộn mã tăng và giảm) và danh sách candidate theo RVOL. Không có một dòng "mã đáng chú ý nhất hôm nay và vì sao" |
| Biết vì sao mã đó được chọn? | **Một phần.** Detail có điểm từng thành phần, nhưng ở dạng số, không có câu giải thích |
| Biết nên chờ hay xem xét mua? | **Không** (§12) |
| Biết rủi ro chính? | **Không.** Chỉ có nhãn `low_price` / `low_liquidity` trên alert, ATR hiển thị |
| Biết khi nào tín hiệu mất hiệu lực? | **Không** |
| Quá nhiều chỉ số? | **Có**, với người không chuyên |
| Có thể đơn giản hoá mà giữ chiều sâu? | **Có**: xem đề xuất dưới |

**Đề xuất cải thiện khả năng đọc:**
1. **Thẻ "Setup card"** cho mỗi mã, gồm 4 dòng:
   - *Trạng thái* (ví dụ "Breakout chưa xác nhận");
   - *Lý do* (2–3 yếu tố mạnh nhất);
   - *Rủi ro chính* (ví dụ "đã cao hơn SMA20 3.2 ATR", "thanh khoản < $2M");
   - *Mất hiệu lực khi* (ví dụ "đóng cửa < 31.20").
2. Tách **hai danh sách**: Bullish và Bearish/Avoid.
3. Chế độ **Simple** (mặc định) chỉ hiện score, trạng thái, rủi ro; chế độ **Pro** hiện toàn bộ chỉ báo.
4. Biểu tượng "?" giải thích mỗi chỉ báo bằng 1 câu tiếng Việt.
5. Huy hiệu **"Chưa kiểm định"** trên score và trạng thái cho tới khi có backtest OOS.

## 18. WEB DASHBOARD AUDIT
**Web Dashboard:**
- HTML/JS thuần (`scanner/static/`), dark mặc định, có light/auto;
- đăng nhập bằng token, lưu `sessionStorage` (mất khi đóng tab);
- WebSocket push 30 s và auto refresh có countdown.

Các tab: **Candidates** (bảng, sort, CSV export, chọn phiên, include eligible), **Intraday top**, **Alerts** (filter, hide/unhide, CSV), **Watchlist**, **Symbol** (line chart close + volume, bảng OHLCV, CSV), **Evaluation**, **Backtesting** (bảng, line chart equity, histogram), **About**, **Status** (JSON).

| So sánh | Web | Android |
|---|---|---|
| Ranking theo composite score (`/api/ranking`) | ⬜ **không có** (chỉ candidates theo RVOL) | ✅ |
| Cột composite score trong bảng candidates | ⬜ | ✅ |
| Chart | Line chart close + volume | **Candlestick + zoom/pan/crosshair + SMA20/VWAP** |
| Bộ lọc nâng cao / preset | ⬜ (chỉ sort, filter alert) | ✅ |
| Dashboard tổng quan (leaders, market status, clocks) | ⬜ (chỉ header badges) | ✅ |
| Alert severity / read-unread | ⬜ | ✅ (local) |
| Thông báo | ⬜ | 🟦 |
| CSV export | ✅ | ⬜ |
| Status JSON / health | ✅ | Một phần (Settings) |
| Backtesting / Evaluation | ✅ | ✅ |
| Search | ✅ (tab Symbol) | ✅ (dialog) |
| Update check | — | ✅ |
| Auth | token trong sessionStorage | token trong Android Keystore |
| Refresh | WS 30 s + auto refresh | polling 30 s + ETag |

- **Tính nhất quán dữ liệu:** cả hai đọc **cùng API, cùng DB**, nên dữ liệu và ranking candidates giống nhau.
- **Khác biệt:**
  - VWAP overlay trên Android dùng trường `vwap` của bar (§9);
  - severity chỉ có trên Android;
  - trạng thái đã đọc chỉ có trên điện thoại.
- **Chỉ có trên Web:** CSV export, tab Status.
- **Chỉ có trên Android:** ranking theo score, filter/preset, candlestick tương tác, dashboard, severity, notifications, update check.

## 19. ALERT AND NOTIFICATION SYSTEM

| Mục | Thực tế |
|---|---|
| Quy tắc tạo (server) | `daily_candidate`: mỗi candidate mỗi ngày. `intraday_volume`: eligible AND slot RVOL ≥ 3.0 AND (spike ≥ 2.0 hoặc None) |
| Ngưỡng | env: `INTRADAY_RVOL_ALERT` (3.0), `INTRADAY_SPIKE_ALERT` (2.0) |
| Severity | Tính trên Android: daily = Info; intraday = Warning; Critical khi slot RVOL ≥ 8 hoặc spike ≥ 6; Critical có quality ≠ normal bị hạ xuống Warning |
| Cooldown | Server: 30 phút / mã / phiên (lưu dạng suppressed). Phone: 0–120 phút / mã (mặc định 30) |
| Chống trùng lặp | `dedupe_key = kind\|symbol\|bar_ts` + `INSERT OR IGNORE` |
| Background monitoring | JobScheduler ~15′, cần mạng, persisted qua reboot |
| Push | Local notification sau mỗi lần poll (không phải server push) |
| Sound / Vibration | 4 kênh (critical: sound + rung, importance HIGH; standard; vibrate-only; silent) |
| Quiet hours | Mặc định 22:00–07:00 NZ. Critical mặc định **bỏ qua** quiet hours |
| Watchlist alerts | Lọc "watchlist only" trên phone. Server **không** có quy tắc riêng cho watchlist |
| Signal invalidation alerts | ⬜ |
| Potential exit alerts | ⬜ |

**Đánh giá:**
- *Phát hiện sớm?* Không (độ trễ 20–50+ phút, §8).
- *Quá nhiều?*
  - Daily: 53 alert/ngày (25/11), nhưng mặc định **không** gửi thông báo cho daily (Info).
  - Intraday: tối đa 10 mã × 32 lần chạy. Cooldown giới hạn còn ~1 alert/mã/30 phút. ⏳ chưa có số thật.
- *Cảnh báo dữ liệu cũ?* App hiển thị độ tươi và trạng thái kết nối; server health-check báo stale. Notification **không** kèm cảnh báo stale.
- *Thị trường đóng cửa?* Intraday worker bỏ qua ngoài phiên, nên không có alert. App hiển thị CLOSED + lý do.
- *Bỏ sót?* **Có**:
  1. chỉ top 10 mã;
  2. ~~mỗi lần chạy chỉ xét bar mới nhất~~: **đã sửa ở v0.10.0**, nay xét mọi bar mới;
  3. alert bị suppress do cooldown sẽ không thành thông báo.
- *Gửi khi app đóng hoàn toàn?*
  - **Có**, nếu bật trong Settings và Android không chặn: JobScheduler chạy cả khi app không mở.
  - Nếu người dùng "Force stop" app, Android huỷ job cho tới khi app được mở lại.
  - 🟦 chưa kiểm chứng trên máy thật.
- *Độ trễ đo được?* ⬜ chưa có dữ liệu thật. Từ v0.10.0 mỗi alert ghi `detect_latency_s` và app hiển thị nó, nên sẽ đo được từ phiên 27/11.

## 20. SECURITY, RELIABILITY AND RECOVERY
Không có secret, key, token hay mật khẩu nào trong báo cáo này.

| Mục | Thực tế | Trạng thái |
|---|---|---|
| Authentication | Bearer token. Server chỉ lưu SHA-256; so sánh `hmac.compare_digest`; thiếu cấu hình thì 503 (fail-closed); `/healthz` công khai chỉ trả `{"status"}`. Verify kiểm tra `/api/status` không có token trả **401** | ✅ |
| Android Keystore | Token mã hoá AES-256-GCM, khoá non-exportable trong AndroidKeyStore; backup app tắt (`allowBackup=false`, data extraction rules); không log token | ✅ |
| HTTPS | Caddy + Let's Encrypt; app và network security config chặn cleartext; API chỉ nghe 127.0.0.1 | ✅ |
| Header bảo mật | CSP, X-Frame-Options… (test `test_security_headers_and_index`) | ✅ |
| Secret management | Secrets trên VM: `/etc/nasdaq-scanner-v2/scanner.env` (0600, root). CI: GitHub repository secrets (deploy/verify SSH key, known_hosts, host, signing keystore, `BACKUP_PAR_URL` chỉ trên VM). gitleaks chạy trên mọi PR | ✅ |
| SSH | Chỉ dùng key. Danh tính tách riêng: `nsv2deploy` (forced command deploy/rollback), `nsv2verify` (chỉ-đọc; Verify xác nhận `cat /etc/passwd` bị từ chối). Admin qua OCI Bastion. **Port 22 mở Internet** vì IP runner GitHub không cố định (đã giảm thiểu bằng forced command + key-only). Khoá SSH cũ đã thu hồi sau khi xác minh Bastion | ✅ (rủi ro còn lại: port 22 mở) |
| GitHub Actions permissions | `permissions: contents: read` mặc định; release cần `contents: write`; action pin theo SHA; deploy chỉ từ `master`, cần câu xác nhận gõ tay + SHA256 chính xác | ✅ |
| Android signing key | Tạo trong Cloud Shell; lưu ở GitHub secrets + bản phục hồi trong `~/.nasdaq-scanner-v2/android-signing/` (Cloud Shell) và bucket riêng (`keys/android-signing.tar.gz`). Release workflow kiểm tra chứng chỉ trước khi publish | ✅. Phục hồi khoá **chưa diễn tập** |
| Database integrity | `PRAGMA integrity_check` trong health và backup; `integrity_ok=true` | ✅ |
| Backup | Hằng ngày 19:20 ET; giữ 7 bản cục bộ; SHA-256 | ✅ |
| Off-site backup | OCI Object Storage qua PAR **chỉ-ghi** (VM không đọc, liệt kê hay xoá được); MD5; If-None-Match; lifecycle 30 ngày. PAR hết hạn ~11/2027 | ✅ |
| Restore testing | **Tự động sau mỗi backup** (giải nén, integrity, so số dòng từng bảng). Lần gần nhất: `ok=true, mismatched_tables=[]`. Drill W4 production đầu tiên 26/11/2026 | ✅ |
| Rollback | `deploy.yml action=rollback vX` chuyển symlink về bản đã cài. **Diễn tập W5 thành công** 26/11/2026. Migration non-additive chặn rollback code-only | ✅ |
| Monitoring | Verify 2 lần mỗi ngày làm việc (≈10:17 ET trong phiên, ≈18:47 ET sau scan). Workflow fail thì GitHub gửi email chủ sở hữu. Không có uptime monitor độc lập (ví dụ ping 5 phút) | 🟦 |
| Failure recovery | Collector: checkpoint theo transaction, retry/backoff, 401/403 dừng run. Worker failure hiện trong health-check | ✅ |
| VM recovery | Script Cloud Shell idempotent + backup off-VM | ⬜ chưa diễn tập toàn phần |
| Disaster recovery | RPO ≈ 24 h (backup hằng ngày). RTO ước tính 1–2 h (chủ sở hữu phải chạy script) | ⬜ chưa diễn tập |

## 21. COMPLETE TESTING REPORT

| Loại | Số lượng | Kết quả | Lần chạy gần nhất / bằng chứng |
|---|---|---|---|
| Backend unit + integration (pytest) | **179** | 179 passed, 0 failed, 0 skipped | Local 2026-11-26 ~11:00 UTC (21.8 s); CI `test` trên PR #23 / #24 (run 45804027973) |
| — theo file | api 29, backtest 13, backup_workers 18, calendar 7, cloudshell_gate 11, collector 9, db 9, evaluate 6, indicators 7, integration_cli 1, release 11, scan 9, signals 9, universe 4, validation 36 | | `tests/` |
| Android core unit tests (JUnit) | **32** | 32 passed | Local `gradle :core:test` 2026-11-26; CI `android.yml` (PR #23, release android-v0.5.0) |
| Android build + lint (`abortOnError`) | 1 build | pass | CI PR #23 `build` job; release `android-v0.5.0` |
| Android UI/instrumented tests | **0** | ⬜ chưa có | — |
| Web UI tests | Kiểm tra sự có mặt của control trong HTML (pytest) + chụp Playwright thủ công | Một phần | `test_dashboard_ui_controls_present`; screenshots audit |
| Security | gitleaks (mọi PR), test header bảo mật, auth/401, WebSocket auth, quét private key trong log (vm-e2e), pip-audit (trước đây sạch), ShellCheck | pass | CI `gitleaks`, `vm-e2e` |
| Memory | membench quy mô production trong cgroup (5 phase) | pass, peak ≤ 85.5 MB (v0.9.0); v0.10.0 pass (run 45804027973) | CI `memory-budget` |
| Performance | API 210 request / 5.5 s, 0 lỗi (runner) | pass | như trên |
| OS compatibility | Ubuntu 20.04 / 22.04 / 24.04 | pass | CI `os-compat` |
| VM end-to-end | `setup_host.sh` thật trên runner systemd: deploy ×2, rollback, Caddy HTTPS, timers, licence gate, 0 OOM | pass | CI `vm-e2e` |
| Production | Verify: health, release, status, verifier bị giới hạn, HTTPS, 401, health-check | pass | run 45768036650 (v0.9.0) và **45805057487 (v0.10.0, 2026-11-26 10:51 UTC)** |
| Phiên giao dịch thật | Daily: ✅ 1 phiên (25/11). Intraday: ⏳ **0 phiên** | — | Verify log |
| Backtesting validation (tính đúng) | 13 test (gồm long-only v2): look-ahead, split, missing bar, chi phí, Wilson, median, checkpoint/resume… | pass | `tests/test_backtest.py` |
| Data integrity | integrity_check, migrations, upsert idempotent, checkpoint | pass | `test_db.py`, `test_collector.py` |
| Backup restore | Drill tự động sau mỗi backup + test | pass (production) | backup log 06:19 UTC |
| Rollback | vm-e2e (CI) + W5 production | pass | PR #10 |
| **Hiệu quả tín hiệu đầu tư** | — | **❌ NOT VALIDATED** | — |

**Kết luận về kiểm thử:**
- 211 test tự động pass (179 + 32) cùng nhiều kiểm tra CI cho thấy **phần mềm làm đúng điều nó được thiết kế**.
- Các test này **không** chứng minh tín hiệu có khả năng dự báo hay tạo lợi nhuận.

## 22. AI AND MACHINE LEARNING READINESS

| Yếu tố | Hiện trạng | Sẵn sàng? |
|---|---|---|
| Historical data | ~1 năm daily cho ~3,160 mã (756k bars); 5-min: 0 (tối đa 60 ngày, 10 mã) | ⚠ Ngắn, một regime |
| Feature dataset | Tính lại được point-in-time từ bars (`metrics_for_session`). **Không có bảng feature lưu theo ngày** cho mọi mã; scan_results chỉ lưu tối đa ~350 mã/ngày | ⬜ |
| Label dataset | Forward returns tính được trong backtest (net, 1–20 ngày, MFE/MAE) | 🟨 |
| Data quality | Tốt cho daily (0 lỗi, 0.5% thiếu baseline). Chưa điều chỉnh split | ⚠ |
| Sample size | ~1,800 mã eligible × ~210 phiên ≈ **380k quan sát**, nhưng **tương quan chéo rất cao** trong cùng ngày, số "độc lập" thực tế nhỏ hơn nhiều | ⚠ |
| Feature versioning | `SCORE_VERSION`, `ENGINE_VERSION`, `config_key` trong backtest_runs | 🟦 |
| Train/validation/test | Walk-forward 60/40 theo thời gian trong backtest | 🟦 |
| Point-in-time features | ✅ (chung code với live) | ✅ |
| Model evaluation | IC Spearman, bảng theo band | 🟦 |
| Leakage prevention | Test look-ahead; regime chỉ dùng dữ liệu tới d | ✅ |
| Walk-forward | Một lần chia 60/40, **không** rolling | ⚠ |

**Đánh giá khả thi** (đều **chưa nên triển khai** cho tới khi có ≥ 6–12 tháng snapshot và baseline heuristic đã được kiểm định):

| Bài toán | Khả thi? | Mô hình phù hợp | Ghi chú |
|---|---|---|---|
| Signal classification (tín hiệu tốt/xấu) | Sau 6–12 tháng | Logistic regression có regularisation, gradient boosting nhỏ (LightGBM, depth ≤ 3) | Train offline (GitHub Actions/máy chủ sở hữu); inference trên VM < 50 MB |
| Stock ranking | Sau 6–12 tháng | Learning-to-rank đơn giản / linear | So với baseline score hiện tại bằng IC OOS |
| Breakout probability | Có thể nghiên cứu sớm hơn | Logistic, có **calibration** (isotonic) | Chỉ hiển thị xác suất nếu đã calibrate trên OOS |
| Forward return estimation | Khó, tín hiệu/nhiễu thấp | Quantile regression | Dễ overfit |
| False signal detection | Khả thi nhất | Classifier trên các sự kiện candidate | Nhãn: "thất bại trong 5 ngày" |
| Market regime classification | Khả thi | Rule-based hoặc HMM 2–3 trạng thái trên QQQ + breadth | Cần QQQ |
| Anomaly detection | Khả thi | Robust z-score / isolation forest nhỏ | Gần với thứ đã có (z-score) |
| Risk prediction (biến động/gap) | Khả thi | Linear/GBM trên ATR, gap history | Cần lịch earnings để tốt |

**Không triển khai mô hình ML nào trong audit này.** Điều kiện tiên quyết (§25 P0/P1):
1. bảng snapshot feature hằng ngày cho mọi mã eligible;
2. ≥ 6 tháng snapshot out-of-sample;
3. benchmark QQQ;
4. baseline heuristic được kiểm định.

## 23. FEATURE GAP MATRIX

Cột Implemented / Deployed / Tested / Validated:
- ✅ có;
- 🟦 có nhưng chưa kiểm chứng thực tế;
- ⏳ chờ phiên thật;
- ⬜ không;
- ❌ chưa kiểm định hiệu quả.

"Validated" = đã chứng minh hiệu quả bằng dữ liệu thật (đầu tư) hoặc đã chạy thật (vận hành).

| # | Feature | Impl | Deployed | Tested | Validated | Limitation | Improvement required | Priority |
|---|---|---|---|---|---|---|---|---|
| 1 | Universe NASDAQ common, loại ETF/warrant/… | ✅ | ✅ | ✅ | ✅ vận hành | Loại ADR, unknown | Tuỳ chọn ADR; báo cáo unknown | P3 |
| 2 | Daily collector SIP + checkpoint | ✅ | ✅ | ✅ | ✅ (3,160/3,160) | 365 ngày, raw | Mở rộng lịch sử nếu giấy phép cho phép | P2 |
| 3 | Lịch giao dịch (lễ, đóng sớm, DST) | ✅ | ✅ | ✅ | ✅ | — | — | — |
| 4 | Eligibility (≥ $1, avg20 ≥ 100k) | ✅ | ✅ | ✅ | ❌ | Mã thanh khoản thấp vẫn lọt | Thêm ngưỡng dollar volume | P1 |
| 5 | Daily candidate rule | ✅ | ✅ | ✅ | ❌ | Chỉ bắt sự kiện đã xảy ra | Backtest; thêm rule "sớm" | P0 |
| 6 | Xếp hạng candidate theo RVOL | ✅ | ✅ | ✅ | ❌ | Ưu tiên mã nhỏ có spike | Xếp theo score có hướng + phạt rủi ro | P0 |
| 7 | RVOL / avg20 / change | ✅ | ✅ | ✅ | ❌ | — | — | — |
| 8 | Volume z-score, volume acceleration | ✅ | ✅ | ✅ | ❌ | Trùng lặp với RVOL | Gộp/giảm trọng số | P1 |
| 9 | Close location (pressure **ước lượng**) | ✅ | ✅ | ✅ | ❌ | Không phải order flow | Giữ nhãn "ước lượng" | — |
| 10 | CMF20, MFI14, A/D (intraday) | ✅ | ✅ | ✅ | ❌ | A/D chỉ trong phiên | A/D daily 20 ngày | P2 |
| 11 | ATR14, gap, ROC5, price accel, SMA20 trend | ✅ | ✅ | ✅ | ❌ | — | — | — |
| 12 | Breakout 20 ngày | ✅ | ✅ | ✅ | ❌ | Không xác nhận | Confirmed/failed breakout | P1 |
| 13 | Consolidation | ✅ | ✅ | ✅ | ❌ | Ngưỡng tay | Volatility contraction | P1 |
| 14 | Composite score 0–100 | ✅ | ✅ | ✅ | ❌ | Không hướng, thưởng mã đã tăng | Score bullish/bearish + phạt extension | P0 |
| 15 | `/api/ranking` theo score | ✅ | ✅ | ✅ | ❌ | Chỉ ~350 mã/ngày được lưu | Lưu snapshot đầy đủ | P1 |
| 16 | EMA/RSI/MACD | ⬜ | ⬜ | ⬜ | ⬜ | — | Chỉ thêm nếu backtest cho thấy giá trị gia tăng | P3 |
| 17 | Support/Resistance | ⬜ | ⬜ | ⬜ | ⬜ | — | Đỉnh/đáy 20/50, pivot | P2 |
| 18 | Relative strength vs QQQ/SPY | ⬜ | ⬜ | ⬜ | ⬜ | Không có benchmark | Thêm QQQ/SPY vào collector | P1 |
| 19 | Market breadth / regime live | ⬜ (chỉ backtest) | ⬜ | ⬜ | ⬜ | — | % mã > SMA50, A/D line | P1 |
| 20 | Intraday collector + scan top 10 (v0.10.0: mọi bar mới) | ✅ | ✅ | ✅ synthetic | ⏳ | 10 mã | Mở rộng universe | P1 |
| 21 | Slot RVOL, spike, momentum 15m, VWAP | ✅ | ✅ | ✅ | ⏳❌ | — | — | — |
| 22 | Intraday alerts + cooldown + ghi độ trễ (v0.10.0) | ✅ | ✅ | ✅ | ⏳ | Trễ 20–50′ (ước tính) | Đọc độ trễ thật sau phiên 27/11 | P0 |
| 23 | Daily candidate alerts | ✅ | ✅ | ✅ | ✅ vận hành | 53/ngày (nhiễu) | Chỉ alert theo trạng thái | P2 |
| 24 | Early opportunity rules (accumulation, contraction…) | ⬜ | ⬜ | ⬜ | ⬜ | — | §11 | P1 |
| 25 | Overextended / chase-risk flag (v0.10.0, chỉ thông tin) | ✅ | ✅ | ✅ | ❌ | Ngưỡng 3 ATR bắt cả breakout sạch sau tích luỹ (§26) | Hiệu chỉnh theo backtest; kết hợp ROC5, MFI | **P0** |
| 26 | Pump-and-dump warning | ⬜ | ⬜ | ⬜ | ⬜ | Không có float | Cờ heuristic | P1 |
| 27 | Decision states (WATCH … AVOID) | ⬜ | ⬜ | ⬜ | ⬜ | — | State machine + invalidation | P1 |
| 28 | Invalidation conditions | ⬜ | ⬜ | ⬜ | ⬜ | — | Theo từng trạng thái | P1 |
| 29 | ATR stop reference / R:R | ⬜ | ⬜ | ⬜ | ⬜ | Không đảm bảo khớp | Tham chiếu, không chỉ thị | P1 |
| 30 | Position sizing calculator | ⬜ | ⬜ | ⬜ | ⬜ | Cần đầu vào người dùng | Calculator cục bộ trên phone | P2 |
| 31 | Earnings calendar | ⬜ | ⬜ | ⬜ | ⬜ | Nguồn miễn phí hạn chế | Đánh giá nguồn hợp pháp | P1 |
| 32 | News / halts / SEC filings | ⬜ | ⬜ | ⬜ | ⬜ | — | EDGAR, Nasdaq halts (kiểm tra điều khoản) | P2 |
| 33 | Sector / market cap | ⛔ | ⛔ | ⛔ | ⛔ | Không có nguồn trong gói | SEC SIC codes (EDGAR) | P2 |
| 34 | Spread / quote risk | ⛔ | ⛔ | ⛔ | ⛔ | Không có NBBO | Kiểm tra quote API | P3 |
| 35 | Signal evaluation hằng tuần | ✅ | ✅ (code trên VM) | ✅ | ⬜ chưa chạy production | — | Chờ lần chạy đầu | P0 |
| 36 | Backtest engine (1–20 ngày, chi phí, CI, MFE/MAE; v2 long-only trên mã tăng) | ✅ | ✅ (code) | ✅ (13 test) | ❌ chưa có kết quả thật | Lịch sử 1 năm | Multiple-testing; rolling WF | P0 |
| 37 | Walk-forward / IC | ✅ | ✅ | ✅ | ❌ | 1 lần chia 60/40 | Rolling WF | P1 |
| 38 | Point-in-time snapshot hằng ngày (mọi mã eligible) | ⬜ | ⬜ | ⬜ | ⬜ | — | Bảng `daily_features` (additive) | **P0** |
| 39 | Intraday backtest | ⬜ | ⬜ | ⬜ | ⬜ | Thiếu lịch sử | Sau ≥ 60 ngày intraday | P2 |
| 40 | API (18 route + WS), ETag | ✅ | ✅ | ✅ | ✅ | — | — | — |
| 41 | Auth token SHA-256, fail-closed | ✅ | ✅ | ✅ | ✅ | Một token cho mọi thiết bị | Token theo thiết bị, có thể thu hồi | P2 |
| 42 | Web: candidates/intraday/alerts/watchlist/symbol/CSV | ✅ | ✅ | ✅ | ✅ | Không có ranking score, line chart | Thêm ranking + candlestick | P2 |
| 43 | Web: evaluation/backtesting/about/status | ✅ | ✅ | ✅ | ⬜ chưa có dữ liệu | — | — | — |
| 44 | Android: login/Keystore | ✅ | ✅ | ✅ | ✅ máy thật | — | — | — |
| 45 | Android: dashboard/scanner/filters/presets/sort | ✅ | ✅ | ✅ | ✅ máy thật | Quá nhiều số | Simple mode, setup card | P1 |
| 46 | Android: detail + candlestick zoom/pan/crosshair | ✅ | ✅ | ✅ (core) | 🟦 | 5-min chỉ 10 mã | — | P3 |
| 47 | Android: Smart Value Flash / auto refresh / countdown | ✅ | ✅ | ✅ | ✅ máy thật | — | — | — |
| 48 | Android: alert center (severity, read/unread) | ✅ | ✅ | ✅ | 🟦 | Read-state chỉ cục bộ | — | P3 |
| 49 | Android: background notifications (JobScheduler) | ✅ | ✅ | ✅ (logic) | 🟦 | Không realtime; OEM có thể chặn | Kiểm chứng thực tế; hướng dẫn tắt battery optimisation | P0 |
| 50 | Android: update check | ✅ | ✅ | ✅ | 🟦 | Metadata chỉ cập nhật khi backend deploy | — | P3 |
| 51 | Android: settings/about/release notes/branding | ✅ | ✅ | ✅ | ✅ | — | — | — |
| 52 | Android screenshots / UI tests | ⬜ | — | ⬜ | ⬜ | — | Ảnh từ máy thật; Compose UI tests | P2 |
| 53 | FCM push | ⛔ (theo lựa chọn) | — | — | — | Cần Firebase + key | Không cần nếu polling đủ | P3 |
| 54 | Backup local + off-VM + restore drill | ✅ | ✅ | ✅ | ✅ | PAR hết hạn ~11/2027 | Nhắc gia hạn | P2 |
| 55 | Rollback | ✅ | ✅ | ✅ | ✅ (W5) | — | — | — |
| 56 | VM rebuild / DR drill | ✅ (script) | — | ✅ (stub) | ⬜ | Chưa diễn tập | Diễn tập trên bản sao (không tạo VM) | P2 |
| 57 | Monitoring (Verify 2×/ngày, health-check) | ✅ | ✅ | ✅ | ✅ | Chỉ email khi fail | Ghi peak RAM/CPU vào worker_runs | P2 |
| 58 | Peak RAM/CPU production telemetry | ⬜ | ⬜ | ⬜ | ⬜ | — | cgroup `memory.peak` | P2 |
| 59 | CI/CD (ci, android, release, deploy, verify) | ✅ | ✅ | ✅ | ✅ | Actions minutes | Theo dõi usage | P2 |
| 60 | Giấy phép Alpaca | Chủ sở hữu tự xác nhận | — | — | ⬜ chưa xác minh độc lập | — | Lưu bằng chứng điều khoản | **P0** (pháp lý) |

**Tổng hợp (đếm từ bảng trên, 60 dòng, trạng thái v0.10.0):**
- **Đã triển khai: 40**
  - 15 đã chạy thật và được xác nhận về vận hành;
  - 15 đang chạy nhưng **hiệu quả đầu tư ❌ chưa kiểm định** (các chỉ báo, score, quy tắc, cờ overextended);
  - 7 đã triển khai, **chưa kiểm chứng thực tế** (🟦/⏳: intraday, thông báo nền…);
  - 3 có code nhưng **chưa có kết quả production** (evaluation, backtest dashboards, DR drill).
- **Chưa triển khai: 19** (16 ⬜, 2 ⛔ không khả thi với nguồn hiện tại, 1 ⛔ FCM không chọn).
- **Pháp lý: 1** (giấy phép Alpaca: chủ sở hữu tự xác nhận, chưa xác minh độc lập).

## 24. CRITICAL WEAKNESSES
*Góc nhìn: independent quantitative researcher, software architect, risk specialist. Người viết là người xây dựng hệ thống, nên cố tình nghiêng về phía phê bình.*

### 24.1 Giả định chưa được chứng minh
1. "RVOL cao + biến động ≥ 3%" là dấu hiệu đáng quan tâm cho lợi nhuận **tương lai**. Không có bằng chứng; tài liệu học thuật cho thấy hiệu ứng volume–return ngắn hạn yếu và phụ thuộc regime.
2. Trọng số score (25/10/15/10/15/10/10/5) là chọn tay. Không có cơ sở thống kê.
3. Close location, CMF, MFI phản ánh "dòng tiền". Thực tế chúng chỉ là hàm của OHLCV. Ở đây không có thông tin mua/bán chủ động.
4. Độ trễ 20+ phút "chấp nhận được". Đúng cho phân tích cuối ngày, **sai** cho bắt điểm vào trong phiên.

### 24.2 Chỉ số có thể gây hiểu nhầm
- **Composite score:**
  - người dùng dễ hiểu 90 điểm là "90% khả năng tăng";
  - score không phân biệt hướng, nên mã giảm mạnh cũng điểm cao;
  - score thưởng mã đã tăng mạnh.
- **"Buy/sell pressure"**: tên gọi gợi ý dữ liệu lệnh thật; dù có nhãn "est.", vẫn dễ hiểu nhầm.
- **"Unusual volume z-score"**: phân phối volume lệch phải nặng, nên z ≥ 3 xảy ra thường xuyên hơn nhiều so với 0.13% của phân phối chuẩn. Kịch bản synthetic cho z = 45–49.
- **Severity "Critical"**: chỉ phản ánh volume lớn, không phản ánh rủi ro hay cơ hội.

### 24.3 Tín hiệu dẫn tới mua quá muộn
- Mọi daily candidate chỉ có sau đóng cửa và sau biến động ≥ 3%. Vào lệnh sớm nhất là open hôm sau, thường **sau gap**.
- Breakout không có xác nhận. Từ v0.10.0 có cờ overextended, nhưng score vẫn không phạt: kịch bản #3 (đã tăng ~44% trong 5 phiên) vẫn có score 92.5, đứng đầu, kèm nhãn "Stretched" 9.3 ATR.
- Intraday trễ 20–50+ phút.

### 24.4 Bỏ sót cơ hội
- Intraday chỉ 10 mã từ hôm trước; mã bùng nổ trong phiên bị bỏ qua hoàn toàn.
- Candidate cần move ≥ 3%, nên tích luỹ yên lặng bị loại (kịch bản #1).
- Giá > $100 bị loại khỏi candidate; ADR bị loại.
- Mã mới niêm yết (< 21 phiên) hoặc có halt trong 20 phiên không thể là candidate.

### 24.5 False positives
- Mã giá thấp/thanh khoản thấp với RVOL cực cao đứng đầu danh sách (xếp theo RVOL). Kịch bản #4: giá $1.01, dollar volume ~$130k/ngày, là candidate.
- Split chưa điều chỉnh tạo "biến động" giả trong live scan. Backtest có loại; live thì không.
- Sự kiện đã công bố (earnings, FDA, offering) tạo RVOL và biến động lớn. Hệ thống không biết đó là sự kiện.
- Phiên đóng cửa sớm hoặc sau lễ làm lệch RVOL.

### 24.6 Lỗi/thiếu sót kỹ thuật phát hiện trong audit
1. ~~Strategy backtest mua cả candidate giảm mạnh~~: **đã sửa ở v0.10.0** (engine v2, long-only trên mã tăng).
2. ~~Intraday bỏ qua 2/3 bar khi đánh giá alert~~: **đã sửa ở v0.10.0** (checkpoint từng mã, xét mọi bar mới).
3. VWAP trên chart Android (vwap của bar Alpaca) khác công thức backend (typical price). Sai khác nhỏ nhưng không nhất quán.
4. CMF/MFI intraday dùng 20/15 bar 5-phút gần nhất, có thể **vắt qua phiên trước** (gồm khoảng trống qua đêm).
5. Backtest loại mọi gap > 45% (giả định split), nên cũng loại các biến động thật cực lớn và làm phân phối lệch.
6. Ranking daily chỉ lưu ~350 mã/ngày, nên **không thể tái dựng toàn bộ ranking lịch sử** cho nghiên cứu nếu công thức đổi (vẫn tính lại được từ bars).
7. Không có telemetry peak RAM/CPU trên production.
8. **(mới, v0.10.0)** Cờ `overextended_up` dùng ATR14. Sau giai đoạn tích luỹ chặt, ATR rất nhỏ, nên một breakout +7% bình thường đã vượt 3 ATR (kịch bản #2: 4.4 ATR). Cờ có thể cảnh báo nhầm đúng những setup tốt nhất. Cần backtest để chọn ngưỡng hoặc dùng ATR dài hơn.

### 24.7 Rủi ro dữ liệu
- **Delayed**: ≥ 20 phút; không quote, spread hay order flow.
- **Không có fundamentals/news**: không phân biệt được "tăng vì lý do bền vững" và "tăng vì tin một lần".
- **Lịch sử 1 năm**: mọi kết quả backtest sẽ phản ánh một regime duy nhất (2025–2026). Thống kê có CI rộng.
- **Survivorship**: thiếu mã đã huỷ niêm yết trước khi thu thập, nên kết quả lạc quan.
- **Giấy phép**: chỉ có xác nhận của chủ sở hữu, chưa có bằng chứng điều khoản trong repo.

### 24.8 Rủi ro hạ tầng (VM 1 GB)
- Không có headroom cho intraday toàn thị trường hay ML train.
- CPU baseline 1/8 OCPU: backtest hằng tuần có thể kéo dài, chiếm khoá và làm trễ backup cùng tối.
- VM Always Free có thể bị thu hồi khi nhàn rỗi; khôi phục cần chủ sở hữu.
- Một VM duy nhất, nên mọi sự cố là downtime (không HA). Chấp nhận được cho dùng cá nhân.

## 25. RECOMMENDED IMPROVEMENT ROADMAP
**Nguyên tắc chung:**
- Mọi thay đổi tín hiệu phải qua backtest out-of-sample trước khi trở thành mặc định.
- Không cam kết tỷ lệ thắng.
- Giữ chi phí hạ tầng bổ sung $0.
- **Không triển khai trong audit này.**

| # | Đề xuất | Giá trị | Cách làm kỹ thuật | Dữ liệu | Tài nguyên | Phụ thuộc | Rủi ro | Kiểm chứng | Ưu tiên | Công sức |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Chạy backtest production đầu tiên, công bố kết quả | Biết điểm/tín hiệu nào có giá trị | Đã tự động chạy hằng tuần. Đọc kết quả, viết `SIGNAL_EVALUATION` | Có | ~90 MB, vài–20′ CPU/tuần | — | Kết quả kém | Bảng theo band/flag/horizon, CI | **P0** | 0.5 ngày |
| 2 | Bảng snapshot point-in-time `daily_features` (mọi mã eligible, mỗi ngày) | Có out-of-sample thật về sau; nền cho ML | Migration additive; ghi trong daily scan (streaming) | Có | +~1,800 dòng/ngày (~50–80 MB/năm) | — | Dung lượng DB | Test point-in-time | **P0** | 1 ngày |
| 3 | Tách hướng: score bullish và bearish; candidate xếp theo score có hướng (strategy long-only đã làm ở v0.10.0) | Bỏ trộn tăng/giảm | Sửa `signals.score` (SCORE_VERSION "2") + UI 2 danh sách | Có | — | #1 | Đổi thứ hạng quen thuộc | So IC v1 với v2 OOS | **P0** | 1–2 ngày |
| 4 | Cờ overextended/chase. **Một phần đã làm ở v0.10.0** (extension_atr, ±3 ATR, chỉ thông tin). Còn lại: hiệu chỉnh ngưỡng, ATR dài, kết hợp ROC5/MFI | Tránh mua đuổi | `daily_signals` | Có | nhỏ | #1 | Ngưỡng hiện bắt nhầm breakout sạch | Forward return của mã bị cờ so với không bị cờ | **P0** | 0.5 ngày |
| 5 | Intraday: đánh giá **mọi** bar mới hoàn thành. ✅ **Đã làm ở v0.10.0** | Không bỏ sót bar | Checkpoint theo mã | Có | nhỏ | — | Nhiều alert hơn | Test ✅; ⏳ phiên thật | — | xong |
| 6 | Kiểm chứng intraday phiên thật + đo độ trễ đầu-cuối. Phần ghi độ trễ backend ✅ **đã làm ở v0.10.0** | Biết thực tế | `detect_latency_s` trên alert | Có | — | phiên 27/11 | — | Báo cáo độ trễ | **P0** | 0.5 ngày (đọc kết quả) |
| 7 | Benchmark QQQ/SPY + relative strength + breadth | Bối cảnh thị trường | Thêm QQQ/SPY vào collector (cùng gói); RS percentile | Alpaca SIP | +2 mã | — | QQQ/SPY không phải NASDAQ-listed: cần whitelist | Backtest theo regime | P1 | 1–2 ngày |
| 8 | Rule "early": accumulation, volatility contraction, early volume expansion (\|move\| < 3%) | Phát hiện sớm hơn | Thêm cờ + danh sách "Early watch" | Có | nhỏ | #1, #2 | Nhiều nhiễu | Forward return so với baseline, OOS | P1 | 2–3 ngày |
| 9 | Confirmed / failed breakout | Giảm false breakout | Theo dõi trạng thái qua phiên | Có | nhỏ | #2 | — | Backtest | P1 | 1–2 ngày |
| 10 | State machine quyết định (EARLY WATCH → … → AVOID) + invalidation + setup card | Người dùng hiểu ngay | Bảng `signal_states`; API; UI thẻ 4 dòng | Có | nhỏ | #3, #4, #8, #9 | Người dùng hiểu như chỉ thị | Backtest từng trạng thái; nhãn "chưa kiểm định" | P1 | 4–6 ngày |
| 11 | Tham chiếu rủi ro: ATR stop, mức vô hiệu, R:R, position-size calculator (nhập tay) | Quản lý rủi ro | Tính trên phone, không lưu số vốn trên server | Có | — | #10 | Stop không khớp đúng giá (gap) | MAE thống kê | P1 | 2 ngày |
| 12 | Ngưỡng thanh khoản & cờ pump-risk | Giảm mã rác | dollar volume ≥ $2–5M cho candidate; cờ giá < $5 + RVOL > 10 + move > 30% | Có | — | #1 | Bỏ sót small-cap | So sánh OOS | P1 | 1 ngày |
| 13 | Rủi ro multiple-testing trong báo cáo | Tránh "tìm thấy" giả | Benjamini–Hochberg trên các flag | Có | — | #1 | — | — | P1 | 0.5 ngày |
| 14 | Earnings/news/halts từ nguồn miễn phí hợp pháp | Tránh rủi ro sự kiện | Đánh giá điều khoản EDGAR, Nasdaq halts, Alpaca News (gói Basic?) | Mới | nhỏ | Chủ sở hữu duyệt pháp lý | Giấy phép | — | P1 | 2–4 ngày |
| 15 | UI đơn giản hoá: Simple/Pro mode, 2 danh sách, giải thích "?" | Dễ dùng | Compose | — | — | #10 | — | Thử với chủ sở hữu | P1 | 2–3 ngày |
| 16 | Web parity: ranking score, candlestick | Nhất quán | JS | — | — | — | — | — | P2 | 1–2 ngày |
| 17 | Telemetry: peak RAM (cgroup memory.peak), thời gian job, độ trễ | Vận hành | worker_runs | — | — | — | — | — | P2 | 0.5 ngày |
| 18 | Rolling walk-forward + multiple regimes | Kiểm định tốt hơn | Backtest | Cần thêm thời gian | — | #2 | — | — | P2 | 1–2 ngày |
| 19 | Intraday universe rộng hơn (ví dụ top 50–100 theo snapshot đa mã) | Bắt mã bùng nổ trong phiên | Đo rate limit Alpaca; vẫn trễ 20′ | Có | CPU/RAM vừa phải | #6 | Rate limit; VM | Phiên thật | P2 | 2–3 ngày |
| 20 | Diễn tập DR (restore off-VM vào môi trường CI, không tạo VM) | Tin cậy phục hồi | CI job tải backup? Không: dữ liệu có bản quyền. Diễn tập bằng backup synthetic + quy trình | — | — | — | — | — | P2 | 1 ngày |
| 21 | Chuẩn bị ML (sau ≥ 6–12 tháng #2): false-signal classifier, regime | Cải thiện chọn lọc | Train offline, inference < 50 MB | #2 | Ngoài VM | #1, #2, #7 | Overfit | Rolling OOS, calibration | P3 | 1–2 tuần |
| 22 | Ảnh chụp Android thật + Compose UI tests | Review & chất lượng | — | — | — | — | — | — | P2 | 0.5–1 ngày |

**Thứ tự đề xuất:**
1. **Ngay:** #1, #6 (đọc kết quả phiên 27/11), #2. (#5 đã xong; #4 xong một phần.)
2. **Sau khi có kết quả backtest đầu:** #3, #4, #12, #13.
3. **Tiếp theo:** #7, #8, #9.
4. **Sau đó:** #10, #11, #15.
5. **Cuối cùng:** #14, #16–#20.
6. **ML (#21):** chỉ sau khi có đủ snapshot OOS.

## 26. REAL-WORLD EXAMPLES

**Vì sao dùng dữ liệu synthetic:**
- Dữ liệu SIP thật nằm trên VM. Gói review **không** được chứa dữ liệu thị trường có bản quyền, và Claude không truy cập được DB production (không có token trong sandbox).
- Vì vậy 5 ví dụ dưới đây là **dữ liệu SYNTHETIC**: chuỗi 21 phiên OHLCV được dựng có chủ đích bằng script `docs/review/scenarios.py` (mã giả "SYN"; chạy lại được: `python docs/review/scenarios.py` từ gốc repo).
- Chúng được chạy qua **đúng code production**: `scanner.scan.metrics_for_session`, `is_eligible`, `is_candidate` và `scanner.backtest.signal_flags` (commit `66f4ada`, v0.10.0).
- Mọi giá trị dưới đây do hệ thống **thực sự tính ra**. **Không có kết quả lịch sử (historical outcome)** vì dữ liệu là synthetic.

**Trường không có trong daily:**
- A/D chỉ tính cho intraday (trong phiên). Ở daily: "—".
- Volume spike là chỉ số intraday. Ở daily, dùng z-score thay thế.

| # | Kịch bản (synthetic) | Giá | Volume | RVOL | z-score | Pressure est. (CL) | ROC5 | CMF20 | MFI14 | Extension (ATR), v0.10.0 | Score (hướng) | Candidate? | Ghi chú tính toán |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Tích luỹ yên lặng, tín hiệu sớm | 19.95 | 1,200,000 | 1.61 | 3.66 | +0.83 | +1.5% | −0.02 | 35.5 | 1.14 | **36.27** (up) | **Không** (move 2% < 3%) | consolidating, range/ATR 1.94 |
| 2 | Đang breakout | 32.40 | 3,600,000 | 4.41 | 49.4 | +0.77 | +7.1% | +0.18 | 71.1 | **4.43 → "Stretched"** | **83.33** (up) | Có | breakout_up, after_consolidation; ATR14 chỉ 1.5% nên cờ overextended bật |
| 3 | Tăng mạnh, nguy cơ mua đuổi | 16.28 | 6,000,000 | 4.08 | 6.08 | +0.82 | **+44.0%** | +0.46 | **83.6** | **9.34 → "Stretched"** | **92.47** (up), cao nhất | Có | trend vs SMA20 **+54%**, range/ATR 8.3, gap +3% |
| 4 | Volume spike không đáng tin (giá thấp, thanh khoản kém) | **1.01** | 2,400,000 | **18.36** | 45.3 | −0.46 | +5.5% | −0.32 | 76.7 | 0.28 | **59.70** (up) | Có (RVOL cao nhất, nên **hạng 1** trong rank theo RVOL) | avg20 $ volume **$129,716** |
| 5 | Mất động lượng / phân phối | 52.61 | 2,700,000 | 2.94 | 23.0 | **−0.91** | −2.2% | +0.11 | 63.2 | 0.28 | **48.90** (down) | Có (move −4.2%) | price accel −5.5%, sell_pressure_est |

### Giải thích từng ví dụ
| # | Hệ thống giải thích được gì | Rủi ro thực tế | Trạng thái phân tích *nên* có (đề xuất, hệ thống **chưa có**) | Điều kiện vô hiệu (đề xuất) |
|---|---|---|---|---|
| 1 | Flags: `unusual_volume_z3`, `buy_pressure_est`, `after_consolidation`, `above_sma20`. **Không** vào danh sách candidate, score thấp | Có thể chỉ là nhiễu | EARLY WATCH | Đóng cửa dưới đáy vùng tích luỹ |
| 2 | 12 flags, gồm breakout_up, cmf_pos, volume_accel_ge_2, **và overextended_up**: cờ bắt nhầm vì ATR nhỏ sau tích luỹ | Breakout 1 ngày có thể thất bại; vào lệnh ở open hôm sau có thể sau gap | WAIT FOR CONFIRMATION (cần phiên sau giữ trên mức breakout) | Đóng cửa lại dưới đỉnh 20 phiên cũ |
| 3 | 13 flags, gồm mfi_ge_80, gap_up, **overextended_up (v0.10.0, nhãn "Stretched")**. Score vẫn cao nhất | Mua đỉnh; mean reversion | TAKE-PROFIT REVIEW / AVOID NEW ENTRY | — |
| 4 | Candidate, RVOL 18× nên đứng đầu. Nếu là alert sẽ có nhãn `low_price` (< $2). CMF âm, CL âm | Pump-and-dump, spread lớn, khó thoát lệnh | AVOID | — |
| 5 | Flags: `sell_pressure_est`, `unusual_volume_z3`; score hướng "down" 48.9; **vẫn nằm trong cùng danh sách candidate với mã tăng** | Phân phối, đảo chiều | EXIT / SELL REVIEW (nếu đang nắm giữ) | Đóng cửa trên đỉnh phiên phân phối |

**Bài học từ 5 ví dụ:**
1. Score đo **cường độ sự kiện đã xảy ra**.
2. Score ưu tiên kịch bản mua đuổi (#3) hơn breakout sạch (#2). Cờ overextended mới (v0.10.0) bắt đúng #3 nhưng cũng bắt nhầm #2, nên ngưỡng cần hiệu chỉnh.
3. Kịch bản sớm (#1) bị bỏ qua.
4. Mã rác (#4) xếp hạng 1 theo RVOL.
5. Mã đang phân phối (#5) vẫn là "candidate".

Kết quả này khớp với các điểm yếu ở §24 và là cơ sở cho đề xuất P0 ở §25.

Dữ liệu đầy đủ (JSON từng kịch bản, gồm mọi component): Phụ lục C của gói review.

## 27. SOURCE CODE AND EVIDENCE MAP

### 27.1 Cấu trúc repository (rút gọn)
```
scanner/                 backend Python (FastAPI, workers, scanner, backtest)
  config.py              thresholds (SCAN_*, ELIG_*), settings from env
  db.py, migrations/     SQLite WAL, 0001_initial.sql, 0002_backtest_runs.sql (additive)
  universe.py            nasdaqlisted.txt → classify()/refresh_universe()
  alpaca.py, collector.py  SIP client (no IEX), batching, checkpoints, retries
  market_calendar.py     holidays, early closes, DST
  indicators.py          RVOL, avg volume, pct change, slot RVOL, spike, momentum, close location, A/D, CMF, MFI
  signals.py             gap, ATR, z-score, volume/price acceleration, breakout, consolidation, SMA20 trend, VWAP, score()
  scan.py                daily_metrics/metrics_for_session/run_daily_scan, intraday_metrics_for/run_intraday_scan, alerts
  evaluate.py            point-in-time signal evaluation (weekly)
  backtest.py            backtest engine (signal evaluation + strategy, IC, walk-forward)
  workers.py             run_daily/run_intraday/refresh_evaluation/refresh_backtest, locks, licence gate
  backup.py, health.py   backup, restore drill, off-VM upload, health-check
  api.py, static/        REST + WS API, web dashboard (index.html, app.js, style.css)
  app_release.json       Android release metadata for the update check
  cli.py, synthetic.py   CLI, synthetic data (feed=synthetic)
android/core/            JVM module: Models, ScannerApi, Filters, Format, ChartMath (Viewport, Overlays), Live (FlashTracker, RefreshPolicy), Alerts (severity, rules, read state, versions)
android/app/             Compose UI (ui/*), MainActivity, security/TokenStore (Keystore), monitor/AlertMonitor (JobScheduler, notifications)
deploy/                  oci/ (cloudshell_setup, offsite_backup_setup, android_signing_setup), vm/ (installer, forced commands, Caddyfile), systemd/, release/
.github/workflows/       ci.yml, android.yml, release.yml, deploy.yml, verify.yml
tests/                   175 pytest tests; scripts/membench.py, ci_vm_e2e.sh, ci_os_compat.sh
docs/                    FORMULAS, BACKTESTING_SPEC, SIGNAL_EVALUATION, RUNBOOK, FREE_TIER_LIMITS, ANDROID_*, PHASE_5_*, audit docs
```

### 27.2 Công thức và chức năng quan trọng → vị trí
| Chức năng | File::hàm | Phiên bản đầu tiên |
|---|---|---|
| Eligibility / candidate / rank | `scanner/scan.py::is_eligible, is_candidate, rank_key` | v0.1.0 |
| Daily metrics point-in-time | `scanner/scan.py::metrics_for_session` | v0.3.0 (tách để dùng chung) |
| RVOL, CMF, MFI, A/D, close location | `scanner/indicators.py` | v0.1.0 |
| Advanced signals + composite score | `scanner/signals.py::daily_signals, score, WEIGHTS` | v0.5.0 |
| Intraday metrics + alerts + cooldown | `scanner/scan.py::_IntradayContext.metrics_at, run_intraday_scan, in_cooldown` | v0.1.0 / cooldown v0.3.0 / mọi bar + độ trễ v0.10.0 |
| Overextension flag | `scanner/signals.py::daily_signals` (`extension_atr`, `OVEREXTENDED_ATR`) | v0.10.0 |
| Signal evaluation | `scanner/evaluate.py::evaluate` | v0.3.0 |
| Backtest | `scanner/backtest.py::run_backtest, outcomes, signal_flags, _report, _strategy` | v0.7.0 |
| API | `scanner/api.py::create_app` | v0.1.0 → v0.10.0 |
| Backup / restore drill / off-VM | `scanner/backup.py::backup, restore_drill, upload_par` | v0.2.0 / v0.4.0 |
| Android severity / notification rules | `android/core/.../Alerts.kt::AlertRules` | android 0.4.0 |
| Background check | `android/app/.../monitor/AlertMonitor.kt::runOnce, AlertCheckJob` | android 0.4.0 |
| Chart zoom/pan/VWAP | `android/core/.../ChartMath.kt::Viewport, Overlays`; `ui/Components.kt::CandleChart` | android 0.4.0 |

### 27.3 Pull requests (namsattinh/nasdaq-scanner-v2, tất cả merged)
#1 MVP · #2 deploy trên E2.1.Micro (low-memory, licence gate) · #3 fix SQLite cross-thread · #4–#6 Cloud Shell setup · #7 v0.1.1 · #9 v0.2.0 restore drill · #10 W4/W5 drills · #11 v0.3.0 evaluation + cooldown · #13 v0.4.0 off-VM backup · #14 v0.5.0 signals/score/ranking · #15 Android MVP · #16 Release A (Android 0.2.0, backend 0.6.0) · #17 backtest engine v0.7.0 · #18 Release B UI · #19 v0.8.0 · #20 Release C (Android 0.4.0, backend 0.9.0) · #21 release metadata + docs · **#22 audit lần 1** · **#23 v0.10.0 post-audit P0 fixes** · #24 metadata Android 0.5.0.

### 27.4 GitHub Releases
- Backend: v0.1.0, v0.1.1, v0.2.0, v0.3.0, v0.4.0, v0.5.0, v0.6.0, v0.7.0, v0.8.0, v0.9.0, **v0.10.0** (25–26/11/2026).
- Android: android-v0.1.0, v0.2.0, v0.3.0, v0.4.0, **v0.5.0**.

### 27.5 Bằng chứng GitHub Actions
- Verify production: run 45768036650 (v0.9.0) và **45805057487 (v0.10.0, 2026-11-26 10:51 UTC)**.
- Deploy v0.10.0: run 45803950128.
- CI PR #23/#24 (test, memory-budget, vm-e2e, os-compat): run 45804027973.
- Deploy v0.9.0: run 45767288150.
- CI PR #21 (test, memory-budget, vm-e2e, os-compat): run 45768087405.
- Memory budget gốc: run 45584063513.

### 27.6 So sánh với NASDAQ Scanner phiên bản trước
- V2 được xây dựng **clean-room**: theo chỉ thị của chủ sở hữu, repository cũ **không được truy cập**, và dự án cũ đã được chủ sở hữu cho ngừng.
- Vì vậy báo cáo này **không thể** so sánh code hay công thức với bản cũ. Mọi so sánh cần tài liệu của bản cũ do chủ sở hữu cung cấp cho reviewer độc lập.
- Những điểm V2 khác biệt **theo thiết kế** (không phải theo so sánh):
  - SIP thay vì IEX;
  - quy tắc point-in-time;
  - backup/rollback tự động;
  - app Android native.

## 28. FINAL DELIVERABLES
| File | Nội dung |
|---|---|
| `docs/COMPLETE_SYSTEM_AUDIT.md` | Toàn bộ 28 mục |
| `docs/CURRENT_TECHNICAL_SPEC.md` | Kiến trúc, VM, cost, dữ liệu, universe, scanner, công thức, ranking + phụ lục schema/API |
| `docs/TRADING_SIGNAL_ASSESSMENT.md` | Chỉ báo, score, early detection, decision support, rủi ro, bối cảnh, backtest, ví dụ |
| `docs/CURRENT_ANDROID_APP_SPEC.md` | Màn hình, chức năng, UX, web, alerts, ảnh chụp |
| `docs/RECOMMENDED_IMPROVEMENTS.md` | Gap matrix, điểm yếu, roadmap, ML readiness |
| `NASDAQ_SCANNER_V2_COMPLETE_REVIEW.md` (gốc repo) | **Một file duy nhất** chứa toàn bộ nội dung + phụ lục: schema SQL, FORMULAS, BACKTESTING_SPEC, API spec, JSON kịch bản synthetic, snapshot production đã lược bỏ thông tin nhạy cảm |
| `docs/review/NASDAQ_SCANNER_V2_REVIEW_PACKAGE.zip` | Các file trên + ảnh chụp web (synthetic) + schema + API spec + cấu hình ranking (không secrets) |
| `docs/review/screenshots/web-*.png` | 9 ảnh web thật (Chromium headless, dữ liệu synthetic) |

**Không có trong gói:**
- credentials, API keys, private keys, tokens, signing keys;
- IP VM;
- dữ liệu thị trường thô;
- dữ liệu nhạy cảm.

Tên mã từ danh sách candidate production cũng bị lược bỏ khỏi snapshot.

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

### Phụ lục C. Kết quả 5 kịch bản SYNTHETIC (output của `docs/review/scenarios.py`)
```json
{"scenario": "1_quiet_accumulation", "price": 19.9467, "volume": 1200000, "rvol": 1.6145, "avg20_volume": 743268.9, "change_pct": 0.02, "close_location": 0.8333, "cmf20": -0.0184, "mfi14": 35.477, "eligible": true, "candidate": false, "volume_z": 3.6591, "volume_acceleration": 1.3768, "roc5": 0.0151, "price_acceleration": 0.0196, "breakout_up": false, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.9414, "trend_vs_sma20": 0.0114, "atr14_pct": 0.0099, "gap_pct": 0.0, "avg20_dollar_volume": 14645336.6837, "extension_atr": 1.1372, "overextended_up": false, "score": 36.27, "direction": "up", "components": {"rvol": 8.07, "unusual_volume": 9.15, "move": 3.0, "close_location": 9.17, "breakout": 0.0, "volume_acceleration": 1.88, "money_flow": 0.0, "liquidity": 5}, "coverage": 1.0, "flags": ["unusual_volume_z3", "buy_pressure_est", "after_consolidation", "above_sma20"]}
{"scenario": "2_breakout", "price": 32.3995, "volume": 3600000, "rvol": 4.4059, "avg20_volume": 817091.8, "change_pct": 0.0726, "close_location": 0.7692, "cmf20": 0.1767, "mfi14": 71.0945, "eligible": true, "candidate": true, "volume_z": 49.4316, "volume_acceleration": 2.1341, "roc5": 0.0707, "price_acceleration": 0.0686, "breakout_up": true, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.2759, "trend_vs_sma20": 0.0725, "atr14_pct": 0.0153, "gap_pct": 0.0, "avg20_dollar_volume": 24685787.9892, "extension_atr": 4.4257, "overextended_up": true, "score": 83.33, "direction": "up", "components": {"rvol": 22.03, "unusual_volume": 10.0, "move": 10.89, "close_location": 8.85, "breakout": 15, "volume_acceleration": 5.67, "money_flow": 5.89, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "buy_pressure_est", "momentum_up_5pct", "price_accel_pos", "cmf_pos", "breakout_up", "after_consolidation", "overextended_up", "above_sma20"]}
{"scenario": "3_overextended_chase_risk", "price": 16.2767, "volume": 6000000, "rvol": 4.0824, "avg20_volume": 1469733.45, "change_pct": 0.12, "close_location": 0.8182, "cmf20": 0.46, "mfi14": 83.6238, "eligible": true, "candidate": true, "volume_z": 6.0759, "volume_acceleration": 2.5931, "roc5": 0.4399, "price_acceleration": 0.274, "breakout_up": true, "breakout_down": false, "consolidating": false, "consolidation_range_atr": 8.2858, "trend_vs_sma20": 0.5439, "atr14_pct": 0.0377, "gap_pct": 0.03, "avg20_dollar_volume": 16407706.9179, "extension_atr": 9.3391, "overextended_up": true, "score": 92.47, "direction": "up", "components": {"rvol": 20.41, "unusual_volume": 10.0, "move": 15.0, "close_location": 9.09, "breakout": 15, "volume_acceleration": 7.97, "money_flow": 10.0, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "buy_pressure_est", "momentum_up_5pct", "price_accel_pos", "cmf_pos", "mfi_ge_80", "breakout_up", "gap_up", "overextended_up", "above_sma20"]}
{"scenario": "4_unreliable_spike_low_price", "price": 1.013, "volume": 2400000, "rvol": 18.3572, "avg20_volume": 130739.05, "change_pct": 0.08, "close_location": -0.4595, "cmf20": -0.322, "mfi14": 76.7139, "eligible": true, "candidate": true, "volume_z": 45.2701, "volume_acceleration": 6.8861, "roc5": 0.0554, "price_acceleration": 0.0518, "breakout_up": false, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.1504, "trend_vs_sma20": 0.0176, "atr14_pct": 0.0624, "gap_pct": 0.0, "avg20_dollar_volume": 129716.4351, "extension_atr": 0.278, "overextended_up": false, "score": 59.7, "direction": "up", "components": {"rvol": 25.0, "unusual_volume": 10.0, "move": 12.0, "close_location": 2.7, "breakout": 0.0, "volume_acceleration": 10.0, "money_flow": 0.0, "liquidity": 0.0}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "momentum_up_5pct", "price_accel_pos", "cmf_neg", "after_consolidation", "above_sma20"]}
{"scenario": "5_distribution_momentum_loss", "price": 52.6082, "volume": 2700000, "rvol": 2.9428, "avg20_volume": 917507.85, "change_pct": -0.042, "close_location": -0.9143, "cmf20": 0.1066, "mfi14": 63.2459, "eligible": true, "candidate": true, "volume_z": 22.9904, "volume_acceleration": 1.6622, "roc5": -0.0217, "price_acceleration": -0.0553, "breakout_up": false, "breakout_down": false, "consolidating": false, "consolidation_range_atr": 3.5283, "trend_vs_sma20": 0.0051, "atr14_pct": 0.0179, "gap_pct": 0.01, "avg20_dollar_volume": 48017669.197, "extension_atr": 0.2816, "overextended_up": false, "score": 48.9, "direction": "down", "components": {"rvol": 14.71, "unusual_volume": 10.0, "move": 6.3, "close_location": 9.57, "breakout": 0.0, "volume_acceleration": 3.31, "money_flow": 0.0, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "unusual_volume_z3", "sell_pressure_est", "cmf_pos", "above_sma20"]}
```

### Phụ lục D. Snapshot production (Verify run 45805057487, 2026-11-26 10:51 UTC), đã lược bỏ tên mã, đường dẫn và hash
```json
{
  "version": "0.10.0", "previous_release": "v0.9.0", "schema_version": 2, "integrity_ok": true,
  "services": {"api": "active", "timer.universe": "active", "timer.daily": "active", "timer.intraday": "active", "timer.backup": "active"},
  "counts": {"symbols": 5609, "active_common": 3160, "bars": 756544, "alerts": 53, "watchlist": 1},
  "workers": {
    "universe": {"last_run_utc": "2026-11-25T23:34:05Z", "status": "ok", "listed": 5609, "common": 3160, "delisted": 0},
    "daily":    {"last_run_utc": "2026-11-25T23:36:52Z..23:38:58Z", "status": "ok", "requested": 3160, "ok": 3160, "failed": 0,
                 "batches": 127, "scan": {"session_date": "2026-11-25", "symbols_with_bar": 3032, "eligible": 1835,
                 "candidates": 53, "baseline_unavailable": 15, "top10": "[omitted]"}},
    "intraday": {"last_run": null},
    "backup":   {"last_run_utc": "2026-11-26T10:43:48Z..10:44:34Z", "status": "ok", "size_bytes": 33426813,
                 "integrity_ok": true, "uploaded_off_vm": true, "restore_drill": {"ok": true, "mismatched_tables": []}}
  },
  "health_check": {"ok": true, "problems": [], "realtime": false,
    "system": {"mem_total_mb": 952, "mem_available_mb": 534, "swap_total_mb": 2047, "swap_free_mb": 1978,
               "oom_kills_since_boot": 0, "load_1m": 0.43, "load_5m": 0.24, "cpus": 2, "disk_free_mb": 38278}},
  "public_checks": {"/healthz": "{\"status\":\"ok\"}", "/api/status without token": 401}
}
```

### Phụ lục E. FORMULAS (nguyên văn `docs/FORMULAS.md` tại commit audit)

#### Formulas, defaults and assumptions (clean-room)

All values are **proposed explicit defaults** (SCANNER_SPEC). They were not copied from the legacy system; differences from legacy are unknown by design (the old repository was not accessed). Each is covered by tests in `tests/`.

##### Universe and eligibility
| Item | Default | Code |
|---|---|---|
| Source | Nasdaq Trader `nasdaqlisted.txt` (public) | `scanner/universe.py` |
| Common stock | name contains "Common Stock/Shares" or "Ordinary Shares"; not ETF/test/NextShares; no warrant/right/unit/preferred/notes/fund markers; 5-letter symbols ending W/R/U excluded | `classify()` |
| ADRs | **excluded** by default (`INCLUDE_ADR=false`), conservative | config |
| Unknown names | excluded (conservative), reported as `unknown` | |
| Truncation guard | refuse refresh if new list < 50% of active symbols, or footer missing | `refresh_universe()` |
| Delisting | metadata archived to `symbol_archive`, `active=0`; bars and alerts retained | |
| **Global eligibility** (ranking/scanner/websocket/alerts) | common stock AND price ≥ 1 AND avg20 volume ≥ 100,000 | `scan.is_eligible()` |

##### Daily candidates (subset of eligible)
price 1–100 USD, completed daily volume ≥ 500,000, RVOL ≥ 1.5, |move| ≥ 3%, avg20 volume ≥ 100,000.
- **Daily RVOL** = completed session volume / mean volume of the previous 20 **exchange sessions** (calendar-based).
- If any of those 20 sessions has no bar (halt, new listing) → RVOL and avg20 are **unavailable** (None), the symbol cannot be a candidate.
- **Move** = close / previous session close − 1; unavailable if the previous session bar is missing.
- **Rank**: RVOL desc, then |move| desc, then symbol.
- Unfinished current daily bar is never ingested or ranked (session close must be ≤ now − 20 min).
- Intraday top N = first ≤10 ranked candidates, used for the **next** session.

##### Intraday (5-minute bars, regular session only)
- **Slot RVOL** = completed 5-min bar volume / mean of the same ET slot over up to 20 prior sessions; needs ≥10 samples.
- **Spike** = bar volume / mean of the up to 12 preceding bars in the same session; needs ≥6.
- **Momentum** = close / close of the bar 15 minutes earlier (same session) − 1.
- **Close-location pressure proxy** = (2·close − high − low)/(high − low); None if range is zero. This is an OHLC proxy, **not** trade-side buy/sell volume.
- **CMF20, MFI14, A/D**: standard Chaikin/MFI formulas. Zero-range bars contribute 0 money-flow multiplier (standard convention); zero total volume → None.
- Evaluation coverage (v0.10.0): every completed 5-min bar of the current session that was not evaluated before is checked (checkpoint `kv intraday.last_eval.<SYMBOL>`). Before, only the newest bar of each 15-minute run was checked, so 2 of 3 bars were never considered for alerts. The ranking still describes each symbol's newest bar.
- Alert latency (v0.10.0): `details.bar_end_utc`, `details.detected_at`, `details.detect_latency_s` = scan time − bar end (≥ 20 min by the SIP delay).
- Alert `intraday_volume`: eligible AND slot RVOL ≥ 3.0 AND (spike ≥ 2.0 or spike unavailable). Thresholds via env.
- Alert quality label: `low_price` (<$2), `low_liquidity` (bar volume < 5,000), else `normal`. Alerts are filtered/suppressed, **never deleted**.
- Alert cooldown (v0.3.0): an `intraday_volume` alert for a symbol whose last *shown* alert in the same session is less than `INTRADAY_ALERT_COOLDOWN_MIN` (default 30) minutes earlier (by bar time) is still stored, but auto-suppressed with `details.suppressed_reason`. The scanner metrics and thresholds are unchanged. Set the value to 0 to disable.
- Signal evaluation (v0.3.0, `scanner/evaluate.py`): point-in-time re-application of the daily candidate rule over the stored history, using only bars ≤ the signal session.
  - Entry = next session open; exit = close h ∈ {1, 5, 10} sessions after the signal; return = exit/entry − 1.
  - A missing bar or an incomplete horizon gives `None`, never 0.
  - Groups: all candidates, up-move, down-move. Baseline: all eligible symbol-sessions (mean, hit rate, stdev; no median, to keep memory bounded).
  - Includes archived/delisted symbols that have bars.
  - Limitations: residual survivorship, today's classification, no costs or slippage.
  - Runs after every daily scan; also `scanner evaluate`.

##### Feed
- Alpaca Basic, **SIP historical only**, `completed_end = now − 20 min`. No IEX fallback anywhere (client rejects any other feed). Every run/alert stores `feed` and `realtime=false`.
- Dashboard refresh: WebSocket push every 30 s (no Alpaca streaming, because Basic realtime is IEX-only — assumption, verify).

##### Collector
- Checkpoint `scan_state.last_ts` advances only inside the same transaction that stores the bars.
- Overlap 3 days; caps: daily 365 days, intraday 60 days (initial intraday 45 days).
- Mixed batch: symbols whose start dates are within 35 days share one request; window starts at the earliest.
- Failed multi-symbol batch → retried per symbol over each symbol's full window.
- Backoff cycles 0,0,1,3,7 × cadence (daily 1 day, intraday 15 min), capped at 6 h.
- 401/403 = `AuthError`: aborts run, not counted as symbol failure. 429/5xx: up to 5 attempts, exponential, honours Retry-After, ≤60 s each.

##### Calendar
Rule-based NYSE/Nasdaq holidays (incl. Juneteenth from 2022, Good Friday, Saturday-New-Year rule), early closes (Jul 3, day after Thanksgiving, Dec 24), ad-hoc closures list, DST via `zoneinfo`. `scanner.cli calendar-check` stores Alpaca calendar differences as overrides, which take precedence.

##### Configuration
All thresholds above can be overridden with env variables in `/etc/nasdaq-scanner-v2/scanner.env`: `SCAN_PRICE_MIN`, `SCAN_PRICE_MAX`, `SCAN_VOLUME_MIN`, `SCAN_RVOL_MIN`, `SCAN_ABS_MOVE_MIN`, `SCAN_AVG20_VOLUME_MIN`, `SCAN_BASELINE_SESSIONS`, `ELIG_PRICE_MIN`, `ELIG_AVG20_VOLUME_MIN`, `INCLUDE_ADR`, `INTRADAY_RVOL_ALERT`, `INTRADAY_SPIKE_ALERT`, `INTRADAY_ALERT_COOLDOWN_MIN`. The defaults are the owner-approved MVP rules (2026-11-25).

##### Advanced signals and composite score (v0.5.0, `scanner/signals.py`)
Inputs: the signal session's bar plus the prior completed sessions in its 20-session baseline window. Nothing after the session is used. Missing or insufficient data gives `None`, never 0.

| Signal | Formula | Default |
|---|---|---|
| Gap | open / previous close − 1; `gap_up` ≥ +3 %, `gap_down` ≤ −3 % | 3 % |
| ATR14 % | mean of the last 14 true ranges / close; TR = max(H−L, \|H−Cprev\|, \|L−Cprev\|) | 14 |
| Volume z-score | (V − mean(prior 20 V)) / sample stdev(prior 20 V); `unusual_volume` = z ≥ 3. Stdev 0 → None | 20, 3σ |
| Volume acceleration | mean volume of the last 3 sessions (incl. today) / mean of the prior 20 | — |
| Price acceleration | ROC5 now − ROC5 ending 5 sessions ago (ROC5 = C / C₋₅ − 1) | 5 |
| Breakout | `breakout_up`: close > max(high) of the prior 20; `breakout_down`: close < min(low) of the prior 20 | 20 |
| Consolidation | high−low range of the prior 10 sessions / ATR14 ≤ 2.5 → `consolidating` | 10, 2.5 |
| Trend | close / SMA20(prior closes) − 1 | 20 |
| Extension (v0.10.0) | (close − SMA20(prior closes)) / ATR14; `overextended_up` ≥ +3, `overextended_down` ≤ −3. **Information only: not part of the score** (weights unchanged until out-of-sample evidence) | 3 ATR |
| Liquidity | avg20 dollar volume = mean(close × volume) of the prior 20 | — |
| VWAP (intraday) | Σ(typical price × volume) / Σvolume over the session's regular 5-min bars; `price_vs_vwap` = price / VWAP − 1 | — |

**Composite score (0–100):** a heuristic rank of unusual activity, built from published components. **It is not a probability of success.**
- Direction d = sign of today's move. Directional parts count in that direction, so strong down-moves rank like strong up-moves.

| Component | Points |
|---|---|
| RVOL | 25 · clamp(RVOL / 5) |
| Unusual volume | 10 · clamp(z / 4) |
| Move | 15 · clamp(\|change\| / 10 %) |
| Close location | 10 · clamp((CL·d + 1) / 2) |
| Breakout in the move's direction | 15 |
| Volume acceleration | 10 · clamp((VA − 1) / 2) |
| Money flow | 10 · clamp(CMF20·d / 0.3) |
| Liquidity (avg20 dollar volume ≥ $5 M) | 5 |

- A missing input gives 0 points and lowers `coverage` (the share of weights that had data).
- The API returns every component, so each rank can be explained.
- The past behaviour of each score band is measured in the weekly evaluation (`score_buckets`: forward returns by score band, point-in-time).
- The daily candidate rule (MVP) is unchanged. The score only adds a second, documented ordering (`/api/ranking`).

##### Alert severity and notification rules (Android 0.4.0, `android/core/.../Alerts.kt`)
Severity is derived on the phone from server fields; the server's alert rules are unchanged.

| Alert | Severity |
|---|---|
| `daily_candidate` | Info |
| `intraday_volume` | Warning |
| `intraday_volume` with slot RVOL ≥ 8 (`details.rvol_slot`, else `score`) or `details.spike` ≥ 6 | Critical |
| Critical alert whose quality is not `normal` (low price or low liquidity) | capped at Warning |
| Unknown kinds | Info |
| Missing values | never raise severity |

A new alert (id above the last notified id) becomes a notification only if ALL of these hold:
- it is not suppressed;
- daily candidates are enabled, when it is one;
- its severity ≥ the minimum severity (default Warning);
- slot RVOL ≥ the user threshold (default 0 = server rule only);
- it is on the watchlist, when "watchlist only" is set;
- it falls outside quiet hours (default 22:00–07:00 NZ). The window wraps past midnight, and Critical alerts bypass it by default;
- that symbol had no notification within the cooldown (default 30 min), on top of the server cooldown.

Unread state: ids ≤ "read up to", plus at most 500 individually read ids.


### Phụ lục F. BACKTESTING_SPEC (nguyên văn `docs/BACKTESTING_SPEC.md` tại commit audit)

#### Backtesting specification (Phase 5A)

Code: `scanner/backtest.py`. Tests: `tests/test_backtest.py`. Scheduling: `workers.refresh_backtest`, run weekly after the daily scan under the heavy-job lock. CLI: `scanner backtest`. API: `/api/backtest` and `/api/backtest/runs`.

##### Two separate analyses
| | Signal evaluation | Strategy backtest |
|---|---|---|
| Question | What did prices do after a signal? | What would one fixed rule set have returned? |
| Unit | every eligible symbol-session (event) | non-overlapping cohorts every `hold` sessions; **long only, up-move daily candidates** (engine v2, v0.10.0). Before v2, falling candidates were bought too, which mixed momentum and mean-reversion in one result |
| Metrics | n, win rate (Wilson 95 % CI), mean / median / p10–p90, mean 95 % CI, profit factor, expectancy, MFE / MAE, excess vs all-eligible | equity curve, total return, max drawdown, period win rate, annualised Sharpe / Sortino (≥ 8 periods), benchmark |
| Portfolio metrics | **never** | yes |

##### Timing (no look-ahead)
- **Decision** uses bars up to and including the signal session. This is the same `metrics_for_session` code as the production scanner.
- **Entry** is the next session's **open**. The daily scan finishes after the close plus the 20-minute SIP delay, so the signal bar's close was never tradable.
- **Exit** is the close of session t+h, for h ∈ {1, 2, 3, 5, 10, 20}.
- **MFE / MAE** are max(high) / entry − 1 and min(low) / entry − 1 over sessions t+1 … t+h.
- **Costs**: net = gross − (cost_bps + 2 × slippage_bps) / 10⁴. Defaults are 10 bps round trip and 5 bps slippage per side.

##### Data integrity
- **Holidays, early closes and DST** come from the exchange calendar (`MarketCalendar`).
- **Missing bars**:
  - a missing entry bar → the event is counted as `missing_entry_bar` and has no outcome;
  - a gap inside the window → that horizon and all longer ones are `None`, never 0.
- **Splits / corporate actions**: bars are raw (unadjusted). A window is excluded, and counted as `excluded_corporate_action`, when it contains either:
  - an overnight move > 45 %, or
  - a ratio within 2 % of a common split ratio (2–50, forward or reverse).
- **Survivorship**: the universe is the common stocks in this database, including archived ones. Stocks delisted before collection began are missing; this is reported in `integrity` and `limitations`.
- **Classification**: today's classification is used, not the historical one; this is reported.
- **Selection / leakage**:
  - flags and score buckets use only point-in-time data;
  - regime labels use only cross-sectional data up to that session;
  - the walk-forward split is chronological.

##### Breakdowns
- By signal (`signal_flags`, defined in SIGNAL_EVALUATION.md) and by signal pair; the top 25 pairs with n ≥ 30 at 5 days.
- By composite score band, price, RVOL, volume, liquidity (average 20-day dollar volume) and volatility (ATR14 %).
- By market regime: the 20-session trend of the equal-weight mean daily change, and the direction of that session's mean change.
- Time of day is not available (no intraday history yet).

##### Score analysis
- **Information coefficient**: the Spearman correlation between each feature or the score and the net return at 1, 5 and 10 days.
- **Walk-forward**:
  - the score IC and the score-band means are reported separately for the in-sample part (the first 60 % of signal sessions) and the out-of-sample part (the last 40 %);
  - the IC and walk-forward use a deterministic 10 % event sample.
- **Feature correlation** on the same sample. Pairs with |ρ| ≥ 0.8 are flagged as redundant.
- **Production weights are never changed automatically.** A change needs better out-of-sample results across several weekly runs, documented in SIGNAL_EVALUATION.md.

##### Resources (1 OCPU / 1 GB)
- **Streaming**: one symbol's bars at a time.
- **Memory**:
  - statistics are running sums plus 0.25 % histogram bins (1,200 integers per group and horizon);
  - candidate events are kept for the strategy (about 50 per day);
  - the 10 % sample is kept for the IC.
- **Checkpoint**: saved every 400 symbols to `/var/lib/nasdaq-scanner-v2/backtest.checkpoint.json` and resumed when the config and data range match.
- **Storage**: results go to the `backtest_runs` table (additive migration 0002); the last 10 runs are kept.
- **Apps** only read stored results; nothing is computed on request.
- **Budget**: the membench `daily` phase includes the evaluation and the backtest at 3,500 symbols × 365 days.

Measured: 3,500 symbols × 365 days → daily phase peak 80 MB (budget 150 MB), backtest 182 s on the CI/dev machine. The VM is slower (burstable 1/8 OCPU), so expect several minutes, once a week.


### Phụ lục G. SIGNAL_EVALUATION (nguyên văn `docs/SIGNAL_EVALUATION.md` tại commit audit)

#### Signal evaluation: definitions and decision rules

##### Signal flags (`scanner/backtest.signal_flags`)
| Flag | Condition (on the signal session, point-in-time) |
|---|---|
| daily_candidate | the production daily candidate rule |
| rvol_ge_3 | RVOL ≥ 3 |
| unusual_volume_z3 | volume z-score ≥ 3 |
| volume_accel_ge_2 | 3-day / 20-day average volume ≥ 2 |
| buy_pressure_est / sell_pressure_est | close-location ≥ 0.5 / ≤ −0.5 (an **estimate**, not trade-side volume) |
| momentum_up_5pct / momentum_down_5pct | daily change ≥ +5 % / ≤ −5 % |
| price_accel_pos | price acceleration > 5 % |
| cmf_pos / cmf_neg | CMF20 ≥ 0.1 / ≤ −0.1 |
| mfi_ge_80 / mfi_le_20 | MFI14 ≥ 80 / ≤ 20 |
| breakout_up / breakout_down | close above / below the prior 20-session high / low |
| after_consolidation | prior 10-session range ≤ 2.5 × ATR14 |
| gap_up / gap_down | open vs previous close ≥ +3 % / ≤ −3 % |
| above_sma20 / below_sma20 | close vs SMA20 of prior closes |
| overextended_up / overextended_down | (close − SMA20 of prior closes) / ATR14 ≥ +3 / ≤ −3 (v0.10.0; information only, not scored) |

Intraday VWAP, spike and time-of-day signals are only evaluated once enough intraday history exists. Today there is none, so they are not claimed.

##### How results may be read
- A group with **n < 30** is shown with `insufficient_sample`. No conclusion may be drawn from it.
- "Predictive" means all of the following at 5 days, on net returns after costs:
  - the excess over all eligible stocks is positive and its 95 % CI excludes zero;
  - this holds in **both** walk-forward halves.
- The composite score "separates quality" only if out-of-sample band means rise monotonically with the band, and the out-of-sample IC is > 0.
- The score stays a **ranking, never a probability**, until a calibrated model is validated on out-of-sample data (Phase 6).

##### Changing production weights
1. Propose new weights in a PR, with the backtest config and run ids.
2. They must beat the current weights out-of-sample in at least 3 consecutive weekly runs, with no worse drawdown in the strategy test.
3. Bump `SCORE_VERSION` in `scanner/signals.py` and document the change in FORMULAS.md.
4. Never change weights automatically.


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
