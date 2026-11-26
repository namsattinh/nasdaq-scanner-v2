# NASDAQ Scanner V2 — Current Android Application Specification

*Toàn bộ màn hình, chức năng, settings, ảnh chụp và đánh giá UI/UX; so sánh Web; hệ thống cảnh báo.*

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


**Mục lục:** §16 · §17 · §18 · §19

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
