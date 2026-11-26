# NASDAQ Scanner V2 — Recommended Improvements

*Feature gap matrix, điểm yếu nghiêm trọng, lộ trình cải tiến và mức sẵn sàng AI/ML.*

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


**Mục lục:** §1 · §22 · §23 · §24 · §25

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
