# NASDAQ Scanner V2 — Trading Signal Assessment

*Chất lượng tín hiệu, phát hiện sớm, hỗ trợ quyết định, rủi ro, bối cảnh, backtesting, ví dụ.*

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


**Mục lục:** §1 · §9 · §10 · §11 · §12 · §13 · §14 · §15 · §26 · Phụ lục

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

## PHỤ LỤC

### Phụ lục C. Kết quả 5 kịch bản SYNTHETIC (output của `docs/review/scenarios.py`)
```json
{"scenario": "1_quiet_accumulation", "price": 19.9467, "volume": 1200000, "rvol": 1.6145, "avg20_volume": 743268.9, "change_pct": 0.02, "close_location": 0.8333, "cmf20": -0.0184, "mfi14": 35.477, "eligible": true, "candidate": false, "volume_z": 3.6591, "volume_acceleration": 1.3768, "roc5": 0.0151, "price_acceleration": 0.0196, "breakout_up": false, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.9414, "trend_vs_sma20": 0.0114, "atr14_pct": 0.0099, "gap_pct": 0.0, "avg20_dollar_volume": 14645336.6837, "extension_atr": 1.1372, "overextended_up": false, "score": 36.27, "direction": "up", "components": {"rvol": 8.07, "unusual_volume": 9.15, "move": 3.0, "close_location": 9.17, "breakout": 0.0, "volume_acceleration": 1.88, "money_flow": 0.0, "liquidity": 5}, "coverage": 1.0, "flags": ["unusual_volume_z3", "buy_pressure_est", "after_consolidation", "above_sma20"]}
{"scenario": "2_breakout", "price": 32.3995, "volume": 3600000, "rvol": 4.4059, "avg20_volume": 817091.8, "change_pct": 0.0726, "close_location": 0.7692, "cmf20": 0.1767, "mfi14": 71.0945, "eligible": true, "candidate": true, "volume_z": 49.4316, "volume_acceleration": 2.1341, "roc5": 0.0707, "price_acceleration": 0.0686, "breakout_up": true, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.2759, "trend_vs_sma20": 0.0725, "atr14_pct": 0.0153, "gap_pct": 0.0, "avg20_dollar_volume": 24685787.9892, "extension_atr": 4.4257, "overextended_up": true, "score": 83.33, "direction": "up", "components": {"rvol": 22.03, "unusual_volume": 10.0, "move": 10.89, "close_location": 8.85, "breakout": 15, "volume_acceleration": 5.67, "money_flow": 5.89, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "buy_pressure_est", "momentum_up_5pct", "price_accel_pos", "cmf_pos", "breakout_up", "after_consolidation", "overextended_up", "above_sma20"]}
{"scenario": "3_overextended_chase_risk", "price": 16.2767, "volume": 6000000, "rvol": 4.0824, "avg20_volume": 1469733.45, "change_pct": 0.12, "close_location": 0.8182, "cmf20": 0.46, "mfi14": 83.6238, "eligible": true, "candidate": true, "volume_z": 6.0759, "volume_acceleration": 2.5931, "roc5": 0.4399, "price_acceleration": 0.274, "breakout_up": true, "breakout_down": false, "consolidating": false, "consolidation_range_atr": 8.2858, "trend_vs_sma20": 0.5439, "atr14_pct": 0.0377, "gap_pct": 0.03, "avg20_dollar_volume": 16407706.9179, "extension_atr": 9.3391, "overextended_up": true, "score": 92.47, "direction": "up", "components": {"rvol": 20.41, "unusual_volume": 10.0, "move": 15.0, "close_location": 9.09, "breakout": 15, "volume_acceleration": 7.97, "money_flow": 10.0, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "buy_pressure_est", "momentum_up_5pct", "price_accel_pos", "cmf_pos", "mfi_ge_80", "breakout_up", "gap_up", "overextended_up", "above_sma20"]}
{"scenario": "4_unreliable_spike_low_price", "price": 1.013, "volume": 2400000, "rvol": 18.3572, "avg20_volume": 130739.05, "change_pct": 0.08, "close_location": -0.4595, "cmf20": -0.322, "mfi14": 76.7139, "eligible": true, "candidate": true, "volume_z": 45.2701, "volume_acceleration": 6.8861, "roc5": 0.0554, "price_acceleration": 0.0518, "breakout_up": false, "breakout_down": false, "consolidating": true, "consolidation_range_atr": 1.1504, "trend_vs_sma20": 0.0176, "atr14_pct": 0.0624, "gap_pct": 0.0, "avg20_dollar_volume": 129716.4351, "extension_atr": 0.278, "overextended_up": false, "score": 59.7, "direction": "up", "components": {"rvol": 25.0, "unusual_volume": 10.0, "move": 12.0, "close_location": 2.7, "breakout": 0.0, "volume_acceleration": 10.0, "money_flow": 0.0, "liquidity": 0.0}, "coverage": 1.0, "flags": ["daily_candidate", "rvol_ge_3", "unusual_volume_z3", "volume_accel_ge_2", "momentum_up_5pct", "price_accel_pos", "cmf_neg", "after_consolidation", "above_sma20"]}
{"scenario": "5_distribution_momentum_loss", "price": 52.6082, "volume": 2700000, "rvol": 2.9428, "avg20_volume": 917507.85, "change_pct": -0.042, "close_location": -0.9143, "cmf20": 0.1066, "mfi14": 63.2459, "eligible": true, "candidate": true, "volume_z": 22.9904, "volume_acceleration": 1.6622, "roc5": -0.0217, "price_acceleration": -0.0553, "breakout_up": false, "breakout_down": false, "consolidating": false, "consolidation_range_atr": 3.5283, "trend_vs_sma20": 0.0051, "atr14_pct": 0.0179, "gap_pct": 0.01, "avg20_dollar_volume": 48017669.197, "extension_atr": 0.2816, "overextended_up": false, "score": 48.9, "direction": "down", "components": {"rvol": 14.71, "unusual_volume": 10.0, "move": 6.3, "close_location": 9.57, "breakout": 0.0, "volume_acceleration": 3.31, "money_flow": 0.0, "liquidity": 5}, "coverage": 1.0, "flags": ["daily_candidate", "unusual_volume_z3", "sell_pressure_est", "cmf_pos", "above_sma20"]}
```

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
