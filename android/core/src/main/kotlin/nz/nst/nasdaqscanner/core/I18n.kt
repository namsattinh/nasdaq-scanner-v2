package nz.nst.nasdaqscanner.core

/**
 * App language (owner request 2026-12-02: Vietnamese). English is the source language of every UI string;
 * [t] looks the text up in the Vietnamese table:
 *  1. exact match of the whole text;
 *  2. otherwise every multi-word phrase of the table found inside the text is replaced (longest first), so texts built
 *     from fragments and values ("Updated 10:25 · prices delayed about 20 min") are translated piece by piece.
 * Single words are only translated on an exact match, so tickers, numbers and server-generated reasons are not mangled.
 * Unknown text is shown unchanged (English), never blank.
 */
object I18n {
    const val EN = "en"
    const val VI = "vi"
    val LANGUAGES = listOf(VI to "Tiếng Việt", EN to "English")

    @Volatile var lang: String = VI

    private val all: Map<String, String> by lazy { parse(VI_TABLE) }
    private val exact: Map<String, String> by lazy { all.filterKeys { !it.contains('{') } }
    private val phrases: List<Triple<String, Regex, String>> by lazy {
        exact.entries.filter { it.key.length >= 6 && it.key.contains(' ') }
            .sortedByDescending { it.key.length }.map { Triple(it.key, Regex(Regex.escape(it.key)), it.value) }
    }

    /** Table keys with `{n}` (a number such as 2.5, +12%, $3.10, 1,234) or `{s}` (any text, itself translated). */
    private class Template(val regex: Regex, val vi: String, val slots: List<Char>, val inText: Boolean)

    private val templates: List<Template> by lazy {
        all.entries.filter { it.key.contains('{') }.sortedByDescending { it.key.length }.map { (en, vi) ->
            val slots = ArrayList<Char>()
            val rx = StringBuilder()
            var i = 0
            while (i < en.length) {
                if (en.startsWith("{n}", i) || en.startsWith("{s}", i)) {
                    slots.add(en[i + 1])
                    rx.append(if (en[i + 1] == 'n') NUM else "(.+?)")
                    i += 3
                } else { rx.append(Regex.escape(en[i].toString())); i++ }
            }
            Template(Regex(rx.toString()), vi, slots, inText = 's' !in slots)
        }
    }
    private val cache = object : LinkedHashMap<String, String>(256, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, String>?) = size > 3000
    }

    fun t(text: String): String {
        if (lang != VI || text.isBlank()) return text
        exact[text]?.let { return it }
        if (text.none { it.isLetter() }) return text
        synchronized(cache) { cache[text]?.let { return it } }
        val out = translate(text)
        synchronized(cache) { cache[text] = out }
        return out
    }

    private fun translate(text: String): String {
        exact[text]?.let { return it }
        for (tp in templates) {
            val m = tp.regex.matchEntire(text) ?: continue
            return fill(tp, m)
        }
        var out = text
        for (tp in templates) if (tp.inText) out = replaceBounded(out, tp.regex) { fill(tp, it) }
        for ((en, rx, vi) in phrases) if (out.contains(en)) out = replaceBounded(out, rx) { vi }
        // Server reason templates append this unit directly to a dynamic numeric value (e.g. $2.5M/day).
        return out.replace("M/day)", " triệu USD/ngày)")
    }

    private fun fill(tp: Template, m: MatchResult): String {
        var out = tp.vi
        tp.slots.forEachIndexed { k, slot ->
            val v = m.groupValues[k + 1]
            val i = out.indexOf("{$slot}")
            if (i >= 0) out = out.substring(0, i) + (if (slot == 's') translate(v) else v) + out.substring(i + 3)
        }
        return out
    }

    /**
     * Replaces whole-word matches only (a match must not start or end inside a word: "weak close" never matches inside
     * "weak closes"). A translation that starts with a capital letter is lower-cased when it lands mid-sentence and the
     * English text there did not start with a capital ("above the 20-day average" -> "... trung bình 20 ngày").
     */
    private fun replaceBounded(text: String, rx: Regex, value: (MatchResult) -> String): String {
        val sb = StringBuilder()
        var last = 0
        for (m in rx.findAll(text)) {
            val a = m.range.first
            val b = m.range.last + 1
            val first = text[a]
            val lastCh = text[b - 1]
            if ((first.isLetterOrDigit() && a > 0 && text[a - 1].isLetterOrDigit()) ||
                (lastCh.isLetterOrDigit() && b < text.length && text[b].isLetterOrDigit())) continue
            var v = value(m)
            val sentenceStart = a == 0 || text.substring(0, a).trimEnd().let { it.isEmpty() || it.last() in ".:!?·—(\n" }
            if (!sentenceStart && !first.isUpperCase() && v.isNotEmpty() && v[0].isUpperCase() &&
                !(v.length > 1 && v[1].isUpperCase())) v = v[0].lowercaseChar() + v.substring(1)
            sb.append(text, last, a).append(v)
            last = b
        }
        if (last == 0) return text
        return sb.append(text, last, text.length).toString()
    }

    private const val NUM = "([-+]?\\$?\\d[\\d,]*(?:\\.\\d+)?%?)"

    /** Number of entries (tests). */
    fun size(): Int = exact.size

    internal fun parse(table: String): Map<String, String> {
        val m = LinkedHashMap<String, String>()
        table.lineSequence().forEach { line ->
            val i = line.indexOf(" => ")
            if (i > 0) {
                val k = line.substring(0, i).replace("\\s", " ")
                val v = line.substring(i + 4).replace("\\s", " ")
                require(k !in m) { "duplicate i18n key: $k" }
                m[k] = v
            }
        }
        return m
    }
}

/** "English => Tiếng Việt", one per line. `\s` marks a leading/trailing space that must be kept. */
private val VI_TABLE = """
Home => Trang chủ
Ideas => Ý tưởng
Scan => Quét
Portfolio => Danh mục
Alerts => Cảnh báo
Settings => Cài đặt
Trade Ideas => Ý tưởng giao dịch
Portfolio & Watchlist => Danh mục & Theo dõi
Scanner => Bộ quét
Watchlist => Danh sách theo dõi
Back => Quay lại
Open => Mở
Close => Đóng
Cancel => Huỷ
Apply => Áp dụng
Save => Lưu
Delete => Xoá
Add => Thêm
Reset => Đặt lại
Retry => Thử lại
Hide => Ẩn
Unhide => Hiện lại
Undo => Hoàn tác
Off => Tắt
All => Tất cả
Custom => Tuỳ chọn
Manual => Thủ công
Start => Bắt đầu
End => Kết thúc
Loading… => Đang tải…
Checking… => Đang kiểm tra…
Searching… => Đang tìm…
Connecting… => Đang kết nối…
Connecting => Đang kết nối
Connected => Đã kết nối
Reconnecting => Đang kết nối lại
Reconnecting (retrying with backoff) => Đang kết nối lại (thử lại giãn cách)
Offline => Ngoại tuyến
You are offline => Bạn đang ngoại tuyến
Offline — showing last data => Ngoại tuyến — đang hiện dữ liệu gần nhất
Offline — not added => Ngoại tuyến — chưa thêm
Offline: CSV not checked => Ngoại tuyến: chưa kiểm tra CSV
Offline: nothing changed => Ngoại tuyến: không có gì thay đổi
Offline: nothing imported => Ngoại tuyến: chưa nhập gì
error: offline => lỗi: ngoại tuyến
No data. => Không có dữ liệu.
Could not load data => Không tải được dữ liệu
Cannot reach the server. Check your internet connection. => Không kết nối được máy chủ. Hãy kiểm tra mạng Internet.
Session ended. Sign in again. => Phiên đăng nhập đã hết. Hãy đăng nhập lại.
Session ended: the token is no longer valid. Sign in again. => Phiên đã hết: mã truy cập không còn hợp lệ. Hãy đăng nhập lại.
Token not accepted by the server. => Máy chủ không chấp nhận mã truy cập.
The token looks too short. Paste the full dashboard token. => Mã truy cập có vẻ quá ngắn. Hãy dán đầy đủ mã của dashboard.
Sign in => Đăng nhập
Sign out => Đăng xuất
Signed out => Đã đăng xuất
Dashboard access token => Mã truy cập dashboard
Access token => Mã truy cập
Use the same token as the web dashboard. It is verified with the server, then stored encrypted by an\s => Dùng cùng mã truy cập với dashboard web. Mã được máy chủ kiểm tra, rồi lưu mã hoá bằng khoá\s
Android Keystore key. Delayed SIP data, not realtime. No trading. => Android Keystore. Dữ liệu SIP chậm, không phải thời gian thực. Không giao dịch.
Research aid — delayed data, not financial advice => Công cụ nghiên cứu — dữ liệu chậm, không phải lời khuyên tài chính
Research aid from delayed data. Not financial advice or a trading instruction. No orders are placed. => Công cụ nghiên cứu từ dữ liệu chậm. Không phải lời khuyên tài chính hay lệnh giao dịch. App không đặt lệnh nào.
Intelligent Market Analysis => Phân tích thị trường thông minh
Refresh now => Làm mới ngay
Auto refresh => Tự động làm mới
Auto off => Tự động: tắt

What you could do now => Bạn có thể làm gì lúc này
prices delayed about 20 min => giá chậm khoảng 20 phút
Updated\s => Cập nhật\s
Possible new buys: buyers are unusually active and the price is going up. => Có thể mua mới: người mua hoạt động mạnh bất thường và giá đang tăng.
Stocks you own with strong selling pressure: consider selling or reducing. => Mã bạn đang giữ có áp lực bán mạnh: cân nhắc bán hoặc giảm bớt.
Stocks you own that still look healthy: keep them. => Mã bạn đang giữ vẫn ổn: tiếp tục giữ.
Not a buy yet. Keep an eye on these: they may turn into BUY. => Chưa nên mua. Theo dõi các mã này: chúng có thể chuyển thành BUY.
Stocks you own with early warning signs: watch them closely. => Mã bạn đang giữ có dấu hiệu cảnh báo sớm: theo dõi sát.
No holdings yet: import your Sharesies CSV in Portfolio. => Chưa có mã nào đang giữ: hãy nhập file CSV Sharesies trong Danh mục.
None right now. => Hiện chưa có.
More options => Thêm tuỳ chọn
Hide options => Ẩn tuỳ chọn
Experimental => Thử nghiệm
EXPERIMENTAL => THỬ NGHIỆM
VALIDATED => ĐÃ KIỂM CHỨNG
Experimental = rule-based ideas that the historical test has not proven yet.\s => Thử nghiệm = ý tưởng theo luật nhưng chưa được kiểm chứng trên dữ liệu lịch sử.\s
Ratios like 18.2× are ESTIMATED buyer- or seller-initiated trades compared with the same time of day\s => Tỷ lệ như 18.2× là số giao dịch mua (hoặc bán) chủ động ƯỚC TÍNH so với cùng khung giờ\s
in earlier sessions. They are not orders and not a promise about the price. => ở các phiên trước. Đây không phải lệnh đặt và không hứa hẹn gì về giá.
Sort:\s => Sắp xếp:\s
Sort by => Sắp xếp theo
default => mặc định
Disabled:\s => Đã tắt:\s
Custom list size => Số mã tuỳ chọn
Number of ideas => Số ý tưởng
Show experimental (unvalidated) ideas => Hiện ý tưởng thử nghiệm (chưa kiểm chứng)
Include experimental (unvalidated) ideas => Gồm cả ý tưởng thử nghiệm (chưa kiểm chứng)
 · data old =>  · dữ liệu cũ
 · your P/L =>  · lãi/lỗ của bạn
your P/L => lãi/lỗ của bạn
No BUY / SELL / HOLD idea => Không có ý tưởng BUY / SELL / HOLD
Only validated ideas are official. Experimental ideas are still being tested. => Chỉ ý tưởng đã kiểm chứng là chính thức. Ý tưởng thử nghiệm vẫn đang được kiểm tra.
Validation:\s => Kiểm chứng:\s
No supporting evidence recorded => Chưa ghi nhận bằng chứng ủng hộ
No clear reason recorded => Chưa ghi nhận lý do rõ ràng
Evidence against => Bằng chứng ngược lại
Risks => Rủi ro
Risk => Rủi ro
Why => Lý do
Why now => Vì sao là lúc này
Why this stock? => Vì sao chọn mã này?
Why was it picked? => Vì sao mã này được chọn?
What supports it? => Điều gì ủng hộ?
What could make it wrong? => Điều gì có thể khiến nó sai?
What did the price do? => Giá đã diễn biến thế nào?
How fresh is the data? => Dữ liệu mới đến đâu?
How much more buying or selling than normal? => Mua hoặc bán nhiều hơn bình thường bao nhiêu?
Has this signal been proven? => Tín hiệu này đã được kiểm chứng chưa?
Yes: it passed the historical test (still not a guarantee). => Có: đã qua kiểm tra lịch sử (vẫn không phải là bảo đảm).
Not yet: experimental. The historical test has not shown that it works. => Chưa: đang thử nghiệm. Kiểm tra lịch sử chưa cho thấy nó hiệu quả.
Not measured yet for this stock. => Chưa đo cho mã này.
Being measured: needs at least 10 earlier sessions for comparison => Đang đo: cần ít nhất 10 phiên trước để so sánh
the usual number of buy trades and => số giao dịch mua so với bình thường, và
the usual sell trades => số giao dịch bán so với bình thường
for this time of day => cho khung giờ này
% of trades were buys, estimated). => % giao dịch là mua, ước tính).
Advanced details => Chi tiết nâng cao
Hide advanced details => Ẩn chi tiết nâng cao
Advanced => Nâng cao
Simple => Đơn giản
Decision analysis => Phân tích quyết định
In this state since => Ở trạng thái này từ
Last evaluated => Lần đánh giá gần nhất
Valid until (unless re-confirmed) => Hiệu lực đến (nếu không được xác nhận lại)
State history (latest first) => Lịch sử trạng thái (mới nhất trước)
Signal history (latest first) => Lịch sử tín hiệu (mới nhất trước)
Signal history (alerts) => Lịch sử tín hiệu (cảnh báo)
Early or late => Sớm hay muộn
Invalidation => Mức vô hiệu
Levels (references, not forecasts) => Các mức giá (tham khảo, không phải dự báo)
Scenario only, never certain => Chỉ là kịch bản, không bao giờ chắc chắn
Estimated costs (assumptions) => Chi phí ước tính (giả định)
Brokerage fees => Phí môi giới
FX fees => Phí đổi tiền
FX fee each way => Phí đổi tiền mỗi chiều
Slippage each way => Trượt giá mỗi chiều
Round trip total => Tổng chi phí mua + bán
Trade activity (executed trades) => Hoạt động giao dịch (giao dịch đã khớp)
Bars: executed trades per session · line: 20-session average => Cột: số giao dịch khớp mỗi phiên · đường: trung bình 20 phiên
Trade count chart: not enough bars with trade counts. => Biểu đồ số giao dịch: chưa đủ dữ liệu số giao dịch.
Executed trades per session, last => Số giao dịch khớp mỗi phiên, gần nhất
buy trades (est.) => giao dịch mua (ước tính)
sell trades (est.) => giao dịch bán (ước tính)
buy trades vs normal => giao dịch mua so với bình thường
sell trades vs normal => giao dịch bán so với bình thường
all trades vs normal => tổng giao dịch so với bình thường
×N = ESTIMATED buyer- (or seller-) initiated trades compared with the same time of day in earlier sessions (trade-by-trade classification with quotes) => ×N = số giao dịch mua (hoặc bán) chủ động ƯỚC TÍNH so với cùng khung giờ ở các phiên trước (phân loại từng giao dịch theo giá chào)
Strength => Độ mạnh
Strength\s => Độ mạnh\s
Data => Dữ liệu
Data stale => Dữ liệu cũ
Data through => Dữ liệu đến
\ssince\s => \stừ\s
Weakening\s => Đang yếu đi\s
Exp. net\s => Kỳ vọng ròng\s
Holdings:\s => Đang giữ:\s
Holdings => Đang giữ
New BUY opportunity => Cơ hội BUY mới
Position closed => Đã đóng vị thế
POSITION CLOSED => ĐÃ ĐÓNG VỊ THẾ
Signal expired => Tín hiệu hết hạn
Signal invalidated => Tín hiệu bị vô hiệu
Significant holding risk => Rủi ro đáng kể với mã đang giữ
Significant strength change => Độ mạnh thay đổi đáng kể
EXPIRED => HẾT HẠN
INVALIDATED => BỊ VÔ HIỆU
NONE => KHÔNG CÓ

Import Sharesies CSV => Nhập CSV Sharesies
Sharesies → Manage → Download reports → transaction report (CSV). The file is checked first (dry run)\s => Sharesies → Manage → Download reports → transaction report (CSV). File được kiểm tra trước (chạy thử)\s
and imported only after you confirm. No Sharesies password is ever used. => và chỉ nhập sau khi bạn xác nhận. App không bao giờ dùng mật khẩu Sharesies.
CSV check (nothing imported yet) => Kiểm tra CSV (chưa nhập gì)
Rows ready: => Dòng hợp lệ:
new) · rows skipped: => mới) · dòng bị bỏ qua:
Ignored columns: => Cột bị bỏ qua:
Missing required columns: => Thiếu cột bắt buộc:
Please send a sample (values blanked) so the mapping can be added. => Hãy gửi một file mẫu (đã xoá số liệu) để bổ sung cách đọc.
CSV not accepted: => CSV không hợp lệ:
Could not read the file => Không đọc được file
File too large (max 2 MB) => File quá lớn (tối đa 2 MB)
Import failed: => Nhập thất bại:
Imported\s => Đã nhập\s
\stransaction(s); => \sgiao dịch;
duplicate(s) skipped => giao dịch trùng đã bỏ qua
Duplicates are skipped automatically. => Giao dịch trùng được tự động bỏ qua.
Positions and P/L are recalculated. => Vị thế và lãi/lỗ đã được tính lại.
Import history => Lịch sử nhập
  Import history =>   Lịch sử nhập
  Closed positions =>   Vị thế đã đóng
Undo import => Hoàn tác lần nhập
Removes exactly the transactions this import added. Positions, P/L and Trade Ideas are recalculated. => Xoá đúng các giao dịch mà lần nhập này đã thêm. Vị thế, lãi/lỗ và Ý tưởng giao dịch sẽ được tính lại.
 rolled back =>  đã hoàn tác
 · rolled back =>  · đã hoàn tác
Add transaction => Thêm giao dịch
Trade date (YYYY-MM-DD) => Ngày giao dịch (YYYY-MM-DD)
Shares (fractional OK) => Số cổ phiếu (được lẻ)
Price per share (USD) => Giá mỗi cổ phiếu (USD)
Brokerage fee (USD, optional) => Phí môi giới (USD, không bắt buộc)
NZD per USD rate (optional) => Tỷ giá NZD/USD (không bắt buộc)
Symbol must be 1-5 letters => Mã cổ phiếu gồm 1–5 chữ cái
Transaction saved => Đã lưu giao dịch
Transaction deleted => Đã xoá giao dịch
Delete this transaction? => Xoá giao dịch này?
Delete transaction => Xoá giao dịch
Not saved: => Chưa lưu:
Show transactions => Hiện giao dịch
Hide transactions => Ẩn giao dịch
Summary (USD, average-cost method) => Tóm tắt (USD, theo giá vốn bình quân)
Market value => Giá trị thị trường
Unrealised P/L => Lãi/lỗ chưa chốt
Realised P/L => Lãi/lỗ đã chốt
Average cost => Giá vốn bình quân
Shares => Số cổ phiếu
No holdings yet. => Chưa có mã nào đang giữ.
No current holdings recorded. The watchlist is not treated as holdings. => Chưa ghi nhận mã đang giữ. Danh sách theo dõi không được tính là mã đang giữ.
No holdings recorded. Import your Sharesies CSV or add transactions in Portfolio. => Chưa có mã đang giữ. Hãy nhập CSV Sharesies hoặc thêm giao dịch trong Danh mục.
No price yet: value and P/L unavailable => Chưa có giá: chưa tính được giá trị và lãi/lỗ
Holdings confirmed: => Danh mục được xác nhận:
Holdings confirmed as up to date => Đã xác nhận danh mục là mới nhất
Confirm up to date => Xác nhận danh mục mới nhất
Not confirmed recently: SELL/HOLD ideas are paused until you import or confirm. => Lâu chưa xác nhận: ý tưởng SELL/HOLD tạm dừng cho đến khi bạn nhập file hoặc xác nhận.
Only NASDAQ stocks; sold-out positions are hidden => Chỉ cổ phiếu NASDAQ; mã đã bán hết được ẩn
held, but not scanned (NASDAQ only) — no SELL/HOLD ideas => đang giữ nhưng không được quét (chỉ NASDAQ) — không có ý tưởng SELL/HOLD
Your watchlist is empty. => Danh sách theo dõi đang trống.
Empty. Add stocks from the scanner or search. => Trống. Hãy thêm mã từ bộ quét hoặc ô tìm kiếm.
Add symbol => Thêm mã
Search stocks => Tìm cổ phiếu
Symbol or company name => Mã hoặc tên công ty
Symbol => Mã
Remove => Bỏ
★ Watching => ★ Đang theo dõi
☆ Watch => ☆ Theo dõi

Market open => Thị trường đang mở
Market OPEN => Thị trường ĐANG MỞ
Market closed => Thị trường đóng cửa
Closed => Đóng cửa
Closed: weekend => Đóng cửa: cuối tuần
Closed: US holiday => Đóng cửa: ngày lễ Mỹ
Weekend => Cuối tuần
Holiday => Ngày lễ
Pre-market => Trước giờ mở cửa
Pre-open => Trước giờ mở cửa
About\s => Khoảng\s
Intraday (top\s => Trong phiên (tối đa\s
slot RVOL\s => RVOL khung giờ\s
idea => Ý tưởng
negative money flow proxy (CMF20) => dấu hiệu dòng tiền âm (CMF20)
positive money flow proxy (CMF20 from OHLCV, not order flow) => dấu hiệu dòng tiền dương (CMF20 từ OHLCV, không phải dòng lệnh)
close above the 20-session high => giá đóng cửa vượt đỉnh 20 phiên
quiet accumulation proxy: small move, rising volume, positive CMF => dấu hiệu tích luỹ âm thầm: biến động nhỏ, khối lượng tăng, CMF dương
3+ high-volume weak closes in 10 sessions (distribution proxy) => từ 3 phiên đóng cửa yếu với khối lượng cao trong 10 phiên (dấu hiệu phân phối)
risk score\s => điểm rủi ro\s
low liquidity (avg $ => thanh khoản thấp (TB $
low price ($ => giá thấp ($
price stretched far above its 20-day average (chase risk) => giá tăng quá xa trên trung bình 20 ngày (rủi ro mua đuổi)
large gap\s => khoảng trống giá lớn\s
gap up faded into a weak close => giá tăng đầu phiên nhưng suy yếu khi đóng cửa
risk eases if price consolidates back toward the 20-day average => rủi ro giảm nếu giá tích luỹ trở lại gần trung bình 20 ngày
a close back above the breakout level would void the failure => giá đóng cửa trở lại trên mức bứt phá sẽ vô hiệu tín hiệu thất bại
a close back below the breakout level invalidates it => giá đóng cửa dưới mức bứt phá sẽ vô hiệu tín hiệu
a close more than 1 ATR below the resistance/breakout level voids it => giá đóng cửa thấp hơn mức kháng cự/bứt phá hơn 1 ATR sẽ vô hiệu tín hiệu
holding not confirmed recently: SELL/HOLD paused => danh mục chưa được xác nhận gần đây: tạm dừng SELL/HOLD
market data too old to evaluate => dữ liệu thị trường quá cũ để đánh giá
manually tracked; data too old to evaluate => theo dõi thủ công; dữ liệu quá cũ để đánh giá
conditions no longer met => điều kiện không còn được đáp ứng
Possible entry => Có thể cân nhắc điểm vào
Evidence still positive => Bằng chứng vẫn tích cực
Risk to the position => Rủi ro đối với vị thế
Pre-open (session today) => Trước giờ mở cửa (có phiên hôm nay)
Early close today (13:00 ET) => Hôm nay đóng cửa sớm (13:00 ET)
Next open:\s => Mở cửa tiếp theo:\s
The US session runs overnight in New Zealand. => Phiên giao dịch Mỹ diễn ra vào ban đêm theo giờ New Zealand.
Market data through => Dữ liệu thị trường đến
Market data => Dữ liệu thị trường
Data up to => Dữ liệu đến
delayed at least 20 min (not live prices) => chậm ít nhất 20 phút (không phải giá trực tiếp)
not realtime => không phải thời gian thực
NOT realtime => KHÔNG phải thời gian thực
Top opportunities => Cơ hội hàng đầu
Recent important alerts => Cảnh báo quan trọng gần đây
None. Daily-candidate notices are grouped in the Alerts tab. => Không có. Thông báo ứng viên hằng ngày được gom trong tab Cảnh báo.
Today's scan => Lượt quét hôm nay
Opportunities => Cơ hội
Early watch => Theo dõi sớm
Bullish => Tăng giá
Bearish => Giảm giá
Chase risk => Rủi ro đuổi giá
Avoid => Tránh
Daily ranking => Xếp hạng hằng ngày
Intraday => Trong phiên
Intraday (5-min) => Trong phiên (5 phút)
Daily => Hằng ngày
Candidates => Ứng viên
Candidate => Ứng viên
Bullish setups => Mẫu hình tăng
Bearish setups => Mẫu hình giảm
Bullish setup => Mẫu hình tăng
Bearish setup => Mẫu hình giảm
Setup forming => Mẫu hình đang hình thành
Failed setup => Mẫu hình thất bại
Trend continuation => Tiếp diễn xu hướng
Exit watch => Theo dõi thoát
Insufficient data => Không đủ dữ liệu
Breakouts => Bứt phá
Gaps => Khoảng trống giá
Early signs and setups that are still forming: watch, not confirmed. => Dấu hiệu sớm và mẫu hình đang hình thành: theo dõi, chưa xác nhận.
Early signs worth watching; no setup yet. => Dấu hiệu sớm đáng theo dõi; chưa có mẫu hình.
Confirmed bullish setups and trend continuation. => Mẫu hình tăng đã xác nhận và xu hướng tiếp diễn.
Bearish setups, failed setups and exit watch. => Mẫu hình giảm, mẫu hình thất bại và theo dõi thoát.
Chase risk and avoid: stretched, illiquid, low-priced or high-risk. => Rủi ro đuổi giá và nên tránh: giá kéo căng, thanh khoản thấp, giá thấp hoặc rủi ro cao.
Bullish or forming setups with a risk score below 40, by bullish score. => Mẫu hình tăng hoặc đang hình thành có điểm rủi ro dưới 40, xếp theo điểm tăng.
Tight range near resistance; waiting for a breakout. => Biên độ hẹp gần kháng cự; đang chờ bứt phá.
Breakout with supporting signals; check the invalidation level. => Bứt phá có tín hiệu ủng hộ; hãy kiểm tra mức vô hiệu.
Rising 20-day trend with higher lows. => Xu hướng 20 ngày đi lên với các đáy cao dần.
Already stretched far above its average; late entry risk. => Giá đã kéo xa trên mức trung bình; rủi ro vào lệnh muộn.
Breakout or gap failed; price closed back below. => Bứt phá hoặc khoảng trống giá thất bại; giá đóng cửa quay xuống dưới.
A previous bullish state is weakening. => Trạng thái tăng trước đó đang yếu đi.
Bearish signals dominate. => Tín hiệu giảm chiếm ưu thế.
Low price, low liquidity or high risk score. => Giá thấp, thanh khoản thấp hoặc điểm rủi ro cao.
Not enough history; nothing is guessed. => Chưa đủ lịch sử; không đoán mò.
No stocks in this group today. => Hôm nay không có mã nào trong nhóm này.
No stock matches these filters. => Không có mã nào khớp bộ lọc.
No daily scan yet. => Chưa có lượt quét hằng ngày.
No daily scan yet. It runs after each US session (about 11:35 NZ). => Chưa có lượt quét hằng ngày. Lượt quét chạy sau mỗi phiên Mỹ (khoảng 11:35 giờ NZ).
States and scores are research aids from delayed data, not buy/sell instructions or probabilities. => Trạng thái và điểm số là công cụ nghiên cứu từ dữ liệu chậm, không phải lệnh mua/bán hay xác suất.
A ranking, not a probability of success. => Đây là thứ hạng, không phải xác suất thành công.
Filters => Bộ lọc
Reset filters => Xoá bộ lọc
Save as preset => Lưu bộ lọc
Symbol contains => Mã có chứa
Min price => Giá tối thiểu
Max price => Giá tối đa
Min score => Điểm tối thiểu
Min RVOL => RVOL tối thiểu
Min $ vol (M) => Giá trị GD tối thiểu (triệu $)
Max ATR % => ATR % tối đa
A stock with a missing value never passes a filter on that value. => Mã thiếu giá trị sẽ không bao giờ qua bộ lọc theo giá trị đó.
Score => Điểm
Price => Giá
Change => Thay đổi
Volume => Khối lượng
Liquidity => Thanh khoản
Volatility => Biến động
Signal => Tín hiệu
Signals => Tín hiệu
State => Trạng thái
Direction => Hướng
Coverage => Độ phủ dữ liệu
Group => Nhóm
Source => Nguồn
Relative volume => Khối lượng tương đối
Unusual volume => Khối lượng bất thường
Volume spike => Khối lượng tăng đột biến
Scanner metrics => Chỉ số bộ quét
Scanner metrics appear here when this stock is in the latest daily ranking or intraday top 10. => Chỉ số bộ quét hiện ở đây khi mã có trong bảng xếp hạng ngày gần nhất hoặc top 10 trong phiên.
Chart & details => Biểu đồ & chi tiết
Setup (experimental) => Mẫu hình (thử nghiệm)
No research state for this stock yet. It is computed for eligible stocks in the daily scan (server ≥ 0.12.0). => Mã này chưa có trạng thái nghiên cứu. Trạng thái được tính cho các mã đủ điều kiện trong lượt quét hằng ngày.
Switch to Advanced for every indicator and the composite-score breakdown. => Chuyển sang Nâng cao để xem mọi chỉ báo và chi tiết điểm tổng hợp.
Not available:\s => Không có:\s
Unknown => Không rõ
Stretched: price is far above its 20-day average. Chase risk; not a buy signal. => Kéo căng: giá cao hơn xa mức trung bình 20 ngày. Rủi ro đuổi giá; không phải tín hiệu mua.
Stretched far below the 20-day average. => Giá thấp hơn xa mức trung bình 20 ngày.
Low risk => Rủi ro thấp
Medium risk => Rủi ro trung bình
High risk => Rủi ro cao
LOW => THẤP
MEDIUM => TRUNG BÌNH
HIGH => CAO
Risk n/a => Rủi ro: chưa có

Alert center => Trung tâm cảnh báo
Unread => Chưa đọc
Mark all read => Đánh dấu đã đọc hết
mark all read => đánh dấu đã đọc hết
Important only => Chỉ quan trọng
Show hidden => Hiện mục đã ẩn
No alerts. => Không có cảnh báo.
No alerts match the filter. => Không có cảnh báo khớp bộ lọc.
Info => Thông tin
Warning => Cảnh báo
Critical => Nghiêm trọng
Check alerts now => Kiểm tra cảnh báo ngay
Notifications off — turn on in Settings => Thông báo đang tắt — bật trong Cài đặt
Notifications on (Settings → Monitoring & alerts) => Thông báo đang bật (Cài đặt → Theo dõi & cảnh báo)
Notifications are blocked in Android settings for this app. => Thông báo của app đang bị chặn trong cài đặt Android.
Not realtime push: data is delayed SIP. => Không phải thông báo tức thời: dữ liệu SIP bị chậm.
Daily summary: => Tóm tắt hằng ngày:
daily-candidate notices (Info) are hidden. Turn off "Important only" to list them. => thông báo ứng viên hằng ngày (Thông tin) đang ẩn. Tắt "Chỉ quan trọng" để xem.

Appearance => Giao diện
Language / Ngôn ngữ => Ngôn ngữ / Language
Theme => Chủ đề màu
Dark (default) => Tối (mặc định)
Light => Sáng
Follow phone => Theo điện thoại
Smart Value Flash => Nhấp nháy khi giá trị đổi
Changed values flash green (up) or red (down). Direction only, not good/bad. => Giá trị thay đổi nhấp nháy xanh (tăng) hoặc đỏ (giảm). Chỉ là hướng, không phải tốt/xấu.
Flash duration => Thời gian nhấp nháy
Reduce motion => Giảm chuyển động
Turns off flashes and decorative animation. => Tắt nhấp nháy và hiệu ứng trang trí.
Scrolling title bar => Thanh tiêu đề chạy chữ
The top banner text scrolls; turn off for a still banner. => Chữ trên thanh tiêu đề chạy ngang; tắt để đứng yên.
Data & refresh => Dữ liệu & làm mới
Interval (min 15 s to protect the server) => Chu kỳ (tối thiểu 15 giây để bảo vệ máy chủ)
Auto refresh every 30 s does NOT make the data realtime: it is delayed SIP (≥20 min). => Tự làm mới mỗi 30 giây KHÔNG làm dữ liệu thành thời gian thực: đây là dữ liệu SIP chậm (≥20 phút).
Last successful refresh => Lần làm mới thành công gần nhất
Last refresh attempt => Lần thử làm mới gần nhất
Clear cache => Xoá bộ nhớ đệm
Connection & security => Kết nối & bảo mật
Connection:\s => Kết nối:\s
Test connection => Kiểm tra kết nối
The token is only ever sent to the built-in HTTPS backend above. => Mã truy cập chỉ được gửi tới máy chủ HTTPS ở trên.
stored encrypted (Android Keystore) => lưu mã hoá (Android Keystore)
Application => Ứng dụng
App version => Phiên bản app
Backend version => Phiên bản máy chủ
Check for updates => Kiểm tra cập nhật
Check now => Kiểm tra ngay
Up to date => Đã là bản mới nhất
Update available:\s => Có bản cập nhật:\s
Update required:\s => Cần cập nhật:\s
Open release page => Mở trang phát hành
Download the APK there (signed with the same key; installs over this version, data kept). => Tải APK ở đó (cùng khoá ký; cài đè lên bản này, giữ nguyên dữ liệu).
This app:\s => App này:\s
last checked => lần kiểm tra cuối
Could not check => Không kiểm tra được
Monitoring & alerts => Theo dõi & cảnh báo
Alert notifications => Thông báo cảnh báo
Checks the server about every 15 min in the background (Android may delay it to save battery).\s => Kiểm tra máy chủ khoảng 15 phút một lần khi chạy nền (Android có thể trì hoãn để tiết kiệm pin).\s
Without Firebase or any paid push service. For alerts within minutes keep the app open during the US session. => Không dùng Firebase hay dịch vụ trả phí. Muốn nhận cảnh báo trong vài phút, hãy mở app trong phiên Mỹ.
Notify from severity => Thông báo từ mức
Minimum slot RVOL (intraday) => RVOL theo khung giờ tối thiểu (trong phiên)
Watchlist only => Chỉ danh sách theo dõi
Only notify for stocks in your watchlist. => Chỉ thông báo cho mã trong danh sách theo dõi.
Cooldown per stock => Thời gian chờ mỗi mã
Quiet hours (NZ time) => Giờ yên lặng (giờ NZ)
no notifications. => không thông báo.
Critical alerts bypass quiet hours => Cảnh báo nghiêm trọng bỏ qua giờ yên lặng
Sound => Âm thanh
Vibration => Rung
Daily candidate summary => Tóm tắt ứng viên hằng ngày
Also notify end-of-day candidates (severity Info). => Thông báo cả ứng viên cuối ngày (mức Thông tin).
Trade Ideas transitions => Chuyển trạng thái Ý tưởng giao dịch
Sent only when a state changes (never repeated for an unchanged state). Holding risks are Critical. => Chỉ gửi khi trạng thái thay đổi (không lặp lại nếu trạng thái không đổi). Rủi ro với mã đang giữ là mức Nghiêm trọng.
Off = only validated decisions notify. Each notification says which it is. => Tắt = chỉ thông báo quyết định đã kiểm chứng. Mỗi thông báo ghi rõ loại.
Last background check => Lần kiểm tra nền gần nhất
Android channels => Kênh thông báo Android
no limit => không giới hạn
Tapping a notification opens the stock => Chạm vào thông báo sẽ mở mã cổ phiếu
Server:\s => Máy chủ:\s
About => Giới thiệu
About NASDAQ Scanner => Giới thiệu NASDAQ Scanner
Designed & Developed by => Thiết kế & phát triển bởi
Release notes => Ghi chú phát hành
Release Notes => Ghi chú phát hành
Version => Phiên bản
Version\s => Phiên bản\s
Disclaimer => Miễn trừ trách nhiệm
Privacy => Quyền riêng tư
Limitations => Giới hạn
Known limitations => Giới hạn đã biết
Data limitations => Giới hạn dữ liệu
Data source / delay => Nguồn dữ liệu / độ trễ
Infrastructure => Hạ tầng
Technology => Công nghệ
Main features => Tính năng chính
System status => Trạng thái hệ thống
Server health => Tình trạng máy chủ
Last successful daily scan => Lượt quét ngày thành công gần nhất
Last intraday run => Lượt chạy trong phiên gần nhất
Last backtest => Lần kiểm tra lịch sử gần nhất
Last backup => Bản sao lưu gần nhất
OK (database integrity checked) => OK (đã kiểm tra toàn vẹn cơ sở dữ liệu)
Not run yet => Chưa chạy
Updates => Cập nhật
Score methodology => Cách tính điểm
Signal definitions => Định nghĩa tín hiệu
Backtest limitations => Giới hạn của kiểm tra lịch sử
For personal research and education only. Not financial advice. Past results do not guarantee future\s => Chỉ dành cho nghiên cứu và học tập cá nhân. Không phải lời khuyên tài chính. Kết quả quá khứ không bảo đảm\s
returns. The app does not place trades. => lợi nhuận tương lai. App không đặt lệnh giao dịch.
The app talks only to your own NASDAQ Scanner server over HTTPS. Your access token is encrypted\s => App chỉ kết nối với máy chủ NASDAQ Scanner của riêng bạn qua HTTPS. Mã truy cập được mã hoá\s
on this phone with Android Keystore and is never backed up or shared. No analytics or trackers. => trên điện thoại bằng Android Keystore, không bao giờ được sao lưu hay chia sẻ. Không có phân tích hay theo dõi người dùng.

Backtesting => Kiểm tra lịch sử
Backtesting (signal performance & strategy) => Kiểm tra lịch sử (hiệu quả tín hiệu & chiến lược)
See the evidence (backtesting) => Xem bằng chứng (kiểm tra lịch sử)
No backtest yet. It runs weekly after the daily scan. => Chưa có kết quả kiểm tra lịch sử. Việc này chạy hằng tuần sau lượt quét ngày.
Past results only, before costs. Not a prediction or a trading recommendation. => Chỉ là kết quả quá khứ, trước chi phí. Không phải dự báo hay khuyến nghị giao dịch.
net of costs and slippage. Past results only — NOT a guarantee or a prediction. => đã trừ chi phí và trượt giá. Chỉ là kết quả quá khứ — KHÔNG phải bảo đảm hay dự báo.
Sample too small (n < 30): do not draw conclusions. => Mẫu quá nhỏ (n < 30): không nên kết luận.
Grey rows: fewer than 30 events (not meaningful). => Dòng xám: ít hơn 30 sự kiện (không có ý nghĩa).
Win rate => Tỷ lệ thắng
Mean => Trung bình
Median => Trung vị
Profit factor => Hệ số lợi nhuận
Avg net => Trung bình ròng
In-sample => Trong mẫu
Out-of-sample => Ngoài mẫu
Proven => Đã kiểm chứng
only proven signals => chỉ tín hiệu đã kiểm chứng
Historical performance (validated) => Hiệu quả lịch sử (đã kiểm chứng)
Historical signal analysis => Phân tích tín hiệu lịch sử
Strategy backtest (simulated rules) => Kiểm tra chiến lược (luật mô phỏng)
Equity curve versus benchmark => Đường vốn so với chuẩn so sánh
Total return / benchmark => Tổng lợi nhuận / chuẩn
Max drawdown / benchmark => Sụt giảm tối đa / chuẩn
Periods => Giai đoạn
No strategy periods yet. => Chưa có giai đoạn chiến lược.
Return distribution (all eligible, 5 sessions, net) => Phân phối lợi nhuận (mọi mã đủ điều kiện, 5 phiên, ròng)
Baseline: all eligible stocks => Mốc so sánh: mọi mã đủ điều kiện
Benchmark: all eligible => Chuẩn: mọi mã đủ điều kiện
95% CI of the mean => Khoảng tin cậy 95% của trung bình
Signal Analytics => Phân tích tín hiệu
Signal analytics (weekly evaluation) => Phân tích tín hiệu (đánh giá hằng tuần)
No evaluation yet (recomputed weekly after the daily scan). => Chưa có đánh giá (tính lại hằng tuần sau lượt quét ngày).
Position-size calculator => Máy tính khối lượng vị thế
Hide position-size calculator => Ẩn máy tính khối lượng vị thế
Your capital (USD) => Vốn của bạn (USD)
Risk you choose (% of capital) => Mức rủi ro bạn chọn (% vốn)
Entry price => Giá vào
Stop / invalidation price => Giá dừng lỗ / vô hiệu
Target (optional, hypothetical) => Mục tiêu (không bắt buộc, giả định)
Enter all fields; the stop must be below the entry. => Nhập đủ các ô; giá dừng lỗ phải thấp hơn giá vào.
Position value => Giá trị vị thế
Maximum loss at the stop => Lỗ tối đa tại giá dừng
Risk per share => Rủi ro mỗi cổ phiếu
Hypothetical reward : risk => Tỷ lệ lời : lỗ giả định
A stop can fill below its level (overnight gaps, fast markets); the real loss can exceed the maximum shown. => Lệnh dừng lỗ có thể khớp thấp hơn mức đặt (khoảng trống qua đêm, thị trường biến động nhanh); khoản lỗ thực có thể lớn hơn mức tối đa hiển thị.
Prices can move against any signal => Giá có thể đi ngược mọi tín hiệu
Entry reference => Giá vào tham khảo
Stop / exit reference => Giá dừng / thoát tham khảo
Resistance (20-session high) => Kháng cự (đỉnh 20 phiên)
Reward / risk (2R scenario) => Lời / lỗ (kịch bản 2R)
Your position => Vị thế của bạn
Last price => Giá gần nhất
avg US$ => giá vốn US$
fees US$ => phí US$
value US$ => giá trị US$
unrealised US$ => chưa chốt US$
Realised US$ => Đã chốt US$
\snew,\s => \smới,\s
\sduplicate,\s => \strùng,\s
\sskipped => \sbỏ qua
\sunread => \schưa đọc
× norm => × bình thường
Trades\s => Giao dịch\s
In BUY since\s => Là BUY từ\s
In SELL since\s => Là SELL từ\s
In HOLD since\s => Là HOLD từ\s
In WATCH since\s => Là WATCH từ\s
Language => Ngôn ngữ
 EXPERIMENTAL research states, not validated; not buy/sell instructions. => \sTrạng thái nghiên cứu THỬ NGHIỆM, chưa kiểm chứng; không phải lệnh mua/bán.
\s· candidate => \s· ứng viên
\s· off-site copy OK => \s· bản sao ngoài máy chủ OK
Bars appear during the US session (from about 03:30 NZ, plus the delay). => Dữ liệu nến xuất hiện trong phiên Mỹ (từ khoảng 03:30 giờ NZ, cộng độ trễ).
Delayed — NOT Realtime => Chậm — KHÔNG phải thời gian thực
1 day => 1 ngày
3 days => 3 ngày
5 days => 5 ngày
10 days => 10 ngày
20 days => 20 ngày
20-day average => Trung bình 20 ngày
A/D (session) => A/D (phiên)
After consolidation => Sau tích luỹ
Alpaca · SIP delayed (≥20 min) => Alpaca · SIP chậm (≥20 phút)
Android app => Ứng dụng Android
Archived / delisted symbol => Mã đã lưu trữ / huỷ niêm yết
Average trade size (shares) => Cỡ giao dịch trung bình (cổ phiếu)
BULLISH SETUP => MẪU HÌNH TĂNG
BEARISH SETUP => MẪU HÌNH GIẢM
CHASE RISK => RỦI RO ĐUỔI GIÁ
EARLY WATCH => THEO DÕI SỚM
EXIT WATCH => THEO DÕI THOÁT
FAILED SETUP => MẪU HÌNH THẤT BẠI
SETUP FORMING => MẪU HÌNH ĐANG HÌNH THÀNH
TREND CONTINUATION => TIẾP DIỄN XU HƯỚNG
INSUFFICIENT DATA => KHÔNG ĐỦ DỮ LIỆU
INSUFFICIENT EVIDENCE => CHƯA ĐỦ BẰNG CHỨNG
AVOID => TRÁNH
Bar time => Thời điểm nến
Breakout (20-session high / low) => Bứt phá (đỉnh / đáy 20 phiên)
Buy / sell pressure (estimated) => Áp lực mua / bán (ước tính)
Buy/sell pressure (est.) => Áp lực mua/bán (ước tính)
Candidates (all) => Ứng viên (tất cả)
Candidates, down-move => Ứng viên, giảm giá
Candidates, up-move => Ứng viên, tăng giá
Close location (−1 … +1) => Vị trí giá đóng cửa (−1 … +1)
Columns used:\s => Cột đã dùng:\s
Consolidation before today (range/ATR) => Tích luỹ trước hôm nay (biên độ/ATR)
EVIDENCE / NOT VALIDATED until statistically supported out of sample. => BẰNG CHỨNG / CHƯA KIỂM CHỨNG cho tới khi được thống kê ngoài mẫu ủng hộ.
EXPERIMENTAL: not yet proven by the historical test => THỬ NGHIỆM: chưa được kiểm chứng trên dữ liệu lịch sử
Estimate from where the close sits in the bar's range (−1 low … +1 high). Not trade-side volume. => Ước tính từ vị trí giá đóng cửa trong biên độ nến (−1 thấp … +1 cao). Không phải khối lượng theo bên mua/bán.
Executed trades (session) => Giao dịch đã khớp (phiên)
Extension vs SMA20 (ATR units) => Khoảng cách so với SMA20 (đơn vị ATR)
Info = daily candidates · Warning = unusual intraday volume · Critical = slot RVOL ≥ 8 or spike ≥ 6 => Thông tin = ứng viên hằng ngày · Cảnh báo = khối lượng bất thường trong phiên · Nghiêm trọng = RVOL khung giờ ≥ 8 hoặc tăng đột biến ≥ 6
MFE / MAE (avg) => MFE / MAE (trung bình)
Momentum 15 min => Động lượng 15 phút
Momentum ROC 5 sessions => Động lượng ROC 5 phiên
Money flow CMF20 => Dòng tiền CMF20
No research states yet (server ≥ 0.12.0 computes them in the daily scan). => Chưa có trạng thái nghiên cứu (máy chủ tính trong lượt quét ngày).
No scores in this scan: it was computed before the score existed. Rows are ordered by RVOL;\s => Lượt quét này chưa có điểm (được tính trước khi có điểm số). Các dòng xếp theo RVOL;\s
No signal => Không có tín hiệu
No symbols selected yet (the daily scan picks them). => Chưa chọn mã nào (lượt quét ngày sẽ chọn).
Not available to this system:\s => Hệ thống không có:\s
Nothing specific => Không có gì đặc biệt
Only while the app is open; reads results the server already computed. => Chỉ khi app đang mở; đọc kết quả máy chủ đã tính sẵn.
Order flow imbalance => Mất cân bằng dòng lệnh
Point-in-time evaluation of the daily rules: entry = next session open, exit = close after h sessions.\s => Đánh giá luật hằng ngày tại từng thời điểm: vào lệnh = giá mở cửa phiên sau, thoát = giá đóng cửa sau h phiên.\s
Point-in-time replay of the scanner's signals on stored history. Entry = next session open;\s => Chạy lại tín hiệu của bộ quét trên dữ liệu lịch sử tại từng thời điểm. Vào lệnh = giá mở cửa phiên sau;\s
Price accel. / ROC5 => Gia tốc giá / ROC5
Price acceleration (ROC5 change) => Gia tốc giá (thay đổi ROC5)
Ranked by composite score 0–100: a documented ranking, NOT a probability.\s => Xếp theo điểm tổng hợp 0–100: thứ hạng có công thức rõ ràng, KHÔNG phải xác suất.\s
Relative trade count (vs 20 sessions) => Số giao dịch tương đối (so với 20 phiên)
Relative trade size => Cỡ giao dịch tương đối
Research states appear after the next daily scan on server ≥ 0.12.0. => Trạng thái nghiên cứu sẽ có sau lượt quét ngày tiếp theo.
Return distribution histogram => Biểu đồ phân phối lợi nhuận
Server rule => Luật của máy chủ
Sharpe / Sortino (annualised) => Sharpe / Sortino (theo năm)
Signals (daily) => Tín hiệu (hằng ngày)
Signals: EXPERIMENTAL · NOT VALIDATED => Tín hiệu: THỬ NGHIỆM · CHƯA KIỂM CHỨNG
Slot RVOL (time of day) => RVOL theo khung giờ
Small samples (n < 30) are marked and must not be interpreted => Mẫu nhỏ (n < 30) được đánh dấu và không nên diễn giải
Top 10 from the last daily scan (production rule unchanged). 5-min regular-session bars, delayed ≥20 min.\s => Top 10 từ lượt quét ngày gần nhất. Nến 5 phút trong phiên chính, chậm ≥20 phút.\s
Trade count acceleration (vs 5 sessions) => Gia tốc số giao dịch (so với 5 phiên)
Trade count z-score => Z-score số giao dịch
Trend vs SMA20 => Xu hướng so với SMA20
Unusual vol => KL bất thường
VWAP / price vs VWAP => VWAP / giá so với VWAP
Volatility ATR14 => Biến động ATR14
Volume / avg20 => Khối lượng / TB20
Volume accel. (3d/20d) => Gia tốc KL (3n/20n)
Volume acceleration (3d / 20d) => Gia tốc khối lượng (3 ngày / 20 ngày)
About one year of daily history, one market regime, raw (unadjusted) prices,\s => Khoảng một năm dữ liệu ngày, một giai đoạn thị trường, giá thô (chưa điều chỉnh),\s
survivorship bias for stocks delisted before collection, assumed costs and spreads. Labels: INSUFFICIENT\s => thiên lệch sống sót với mã huỷ niêm yết trước khi thu thập, chi phí và chênh lệch giá giả định. Nhãn: INSUFFICIENT\s
Composite score 0–100 = sum of documented components (RVOL, unusual volume, move,\s => Điểm tổng hợp 0–100 = tổng các thành phần có công thức (RVOL, khối lượng bất thường, biến động giá,\s
close location, breakout, volume acceleration, money flow, liquidity). Experimental bullish / bearish / risk\s => vị trí đóng cửa, bứt phá, gia tốc khối lượng, dòng tiền, thanh khoản). Điểm tăng / giảm / rủi ro thử nghiệm\s
scores are separate heuristics. None of them is a probability of success, and none has been validated yet. => là các chỉ số riêng. Không chỉ số nào là xác suất thành công, và chưa chỉ số nào được kiểm chứng.
scores are not probabilities. => điểm số không phải xác suất.
its supporting and contradicting reasons, risks and an invalidation rule. Formulas: docs/FORMULAS.md. => lý do ủng hộ và phản bác, rủi ro và điều kiện vô hiệu. Công thức: docs/FORMULAS.md.
not available (no order data) => không có (không có dữ liệu lệnh đặt)
not trade-side volume. Missing data is shown as —, never as 0. => không phải khối lượng theo bên mua/bán. Dữ liệu thiếu hiện là —, không bao giờ là 0.
the next daily scan recomputes them. A dash means "not computed", never zero. => lượt quét ngày sau sẽ tính lại. Dấu gạch nghĩa là "chưa tính", không phải số 0.
Market data is delayed SIP, never realtime. Buy/sell pressure is an estimate from OHLC bars,\s => Dữ liệu thị trường là SIP chậm, không bao giờ là thời gian thực. Áp lực mua/bán là ước tính từ nến OHLC,\s
Research states (experimental): Early watch, Setup forming, Bullish setup, Trend\s => Trạng thái nghiên cứu (thử nghiệm): Theo dõi sớm, Mẫu hình đang hình thành, Mẫu hình tăng, Tiếp diễn\s
continuation, Chase risk, Failed setup, Exit watch, Bearish setup, Avoid, Insufficient data. Each state lists\s => xu hướng, Rủi ro đuổi giá, Mẫu hình thất bại, Theo dõi thoát, Mẫu hình giảm, Tránh, Không đủ dữ liệu. Mỗi trạng thái có\s
A research label, not a buy/sell instruction;\s => Nhãn nghiên cứu, không phải lệnh mua/bán;\s
Try again later. => Hãy thử lại sau.
\sbars for this symbol. => \snến cho mã này.
vs all => so với tất cả
━ Strategy => ━ Chiến lược
┅ Benchmark => ┅ Chuẩn so sánh
▲ Breakout => ▲ Bứt phá
▲ Gap up => ▲ Gap tăng
▼ Breakdown => ▼ Thủng hỗ trợ
▼ Gap down => ▼ Gap giảm
⚠ Stretched ≥3 ATR above SMA20 => ⚠ Kéo căng ≥3 ATR trên SMA20
⚠ Stretched ≥3 ATR below SMA20 => ⚠ Kéo căng ≥3 ATR dưới SMA20
Oracle Cloud (Always Free) => Oracle Cloud (miễn phí vĩnh viễn)
\s· delayed SIP, not realtime => \s· dữ liệu SIP chậm, không phải thời gian thực
\smin old ·\s => \sphút trước ·\s
: unusual volume (slot RVOL => : khối lượng bất thường (RVOL theo khung giờ
: daily scanner candidate => : ứng viên của lượt quét ngày
: research state changed => : trạng thái nghiên cứu thay đổi
Developed by => Phát triển bởi
Vietnamese language (default) with a Language switch in Settings → Appearance; notifications follow the chosen language => Giao diện tiếng Việt (mặc định), đổi ngôn ngữ trong Cài đặt → Giao diện; thông báo theo ngôn ngữ đã chọn
Updated\\s => Cập nhật\\s
Stocks up today => Mã tăng giá hôm nay
 today => hôm nay
Last price $ => Giá gần nhất $
Strength\\s => Sức mạnh\\s
Trades\\s => Giao dịch\\s
norm => bình thường
Data\\s => Dữ liệu\\s
Sort: => Sắp xếp:
Risk score => Điểm rủi ro
BUY pressure => Áp lực mua
SELL pressure => Áp lực bán
buyer-initiated trades => giao dịch do bên mua chủ động
seller-initiated trades => giao dịch do bên bán chủ động
relative to normal => so với mức bình thường
average daily dollar volume => giá trị giao dịch trung bình mỗi ngày
average volume => khối lượng trung bình
daily average => trung bình ngày
weak close => giá đóng cửa yếu
strong close => giá đóng cửa mạnh
volume increased => khối lượng tăng
price increased => giá tăng
price decreased => giá giảm
above average => cao hơn trung bình
below average => thấp hơn trung bình
not enough data => không đủ dữ liệu
insufficient history => không đủ dữ liệu lịch sử
Chase-risk breakdown => Chi tiết rủi ro mua đuổi
Risk: => Mức rủi ro:
Risk: LOW => Mức rủi ro: THẤP
Risk: MEDIUM => Mức rủi ro: TRUNG BÌNH
Risk: HIGH => Mức rủi ro: CAO
Current price => Giá hiện tại
20-day average (SMA20) => Trung bình 20 ngày (SMA20)
Above SMA20 => Cao hơn SMA20
Extension => Độ kéo giãn
Wait for a pullback toward SMA20; avoid chasing at this extended price. => Chờ giá điều chỉnh về gần SMA20; tránh mua đuổi ở mức giá đã tăng quá xa.
Wait for sideways consolidation or a pullback toward SMA20; avoid chasing. => Chờ giá đi ngang tích luỹ hoặc điều chỉnh về gần SMA20; tránh mua đuổi.
Reference bands: below 5% = low; 5–8% = medium; 8% or more = high. ATR extension can raise the risk band. => Ngưỡng tham khảo: dưới 5% = thấp; 5–8% = trung bình; từ 8% = cao. Độ kéo giãn theo ATR có thể nâng mức rủi ro.
estimated buyer-initiated trades {n}x normal for this time of day => số giao dịch do bên mua chủ động ước tính gấp {n} lần bình thường của khung giờ này
executed trades {n}x the 20-session norm => số giao dịch đã khớp gấp {n} lần mức thường của 20 phiên
trade count accelerating ({n}x the 5-session average) => số giao dịch đang tăng tốc (gấp {n} lần trung bình 5 phiên)
research state {s} => trạng thái nghiên cứu {s}
exit watch: trend weakening after a bullish phase => theo dõi thoát: xu hướng suy yếu sau giai đoạn tăng
distribution proxy (high-volume weak closes) => dấu hiệu phân phối (nhiều phiên đóng cửa yếu với khối lượng cao)
bearish evidence {n} > bullish {n} => bằng chứng giảm {n} > bằng chứng tăng {n}
estimated seller-initiated trades {n}x normal while the price falls => số giao dịch do bên bán chủ động ước tính gấp {n} lần bình thường trong khi giá giảm
position up {n} and price stretched (chase risk) => vị thế đang lãi {n} và giá đã tăng quá xa (rủi ro mua đuổi)
above the 20-day average with bullish evidence => trên trung bình 20 ngày, có bằng chứng tăng
data coverage below 60 % => độ phủ dữ liệu dưới 60 %
stretched: wait for consolidation before any entry => giá tăng quá xa: chờ tích luỹ trước khi vào lệnh
executed trades {n}x normal (activity alone is not a BUY) => số giao dịch đã khớp gấp {n} lần bình thường (chỉ riêng hoạt động mạnh chưa phải tín hiệu BUY)
bearish evidence {n} above bullish {n} => bằng chứng giảm {n} cao hơn bằng chứng tăng {n}
price below its 20-day average => giá dưới trung bình 20 ngày
estimated seller-initiated trades {n}x normal => số giao dịch do bên bán chủ động ước tính gấp {n} lần bình thường
no intraday validation exists yet => chưa có kiểm chứng trong phiên
no intraday validation yet => chưa có kiểm chứng trong phiên
needs a CONSISTENT OUT-OF-SAMPLE backtest verdict for this decision and horizon (currently {s}) => cần kết luận backtest NHẤT QUÁN NGOÀI MẪU cho quyết định và kỳ hạn này (hiện tại: {s})
Lowest risk => Rủi ro thấp nhất
Earliest validated opportunity => Cơ hội đã kiểm chứng sớm nhất
Highest relative trade count => Số giao dịch tương đối cao nhất
INSUFFICIENT EVIDENCE (no backtest result yet) => CHƯA ĐỦ BẰNG CHỨNG (chưa có kết quả backtest)
all trades => tất cả giao dịch
Each symbol has exactly one state per mode and horizon; states update automatically after every evaluation. Validated = proven out-of-sample at this horizon; experimental = rule-based, not validated. Delayed SIP data (not realtime). Not a trading instruction. => Mỗi mã chỉ có đúng một trạng thái cho mỗi chế độ và kỳ hạn; trạng thái tự cập nhật sau mỗi lần đánh giá. Đã kiểm chứng = đã chứng minh ngoài mẫu ở kỳ hạn này; thử nghiệm = theo luật, chưa kiểm chứng. Dữ liệu SIP chậm (không phải thời gian thực). Không phải lệnh giao dịch.
no evaluation yet (runs after each scan and portfolio change) => chưa có đánh giá (chạy sau mỗi lượt quét và mỗi thay đổi danh mục)
holdings not confirmed recently: SELL/HOLD are paused until you import or confirm => danh mục chưa được xác nhận gần đây: SELL/HOLD tạm dừng cho đến khi bạn nhập hoặc xác nhận
no research state for this symbol yet => mã này chưa có trạng thái nghiên cứu
no active research state => không có trạng thái nghiên cứu đang hoạt động
early: before a confirmed breakout => sớm: trước khi bứt phá được xác nhận
confirming: breakout/turn under way => đang xác nhận: bứt phá/đảo chiều đang diễn ra
established trend: later stage => xu hướng đã hình thành: giai đoạn muộn
not determined => chưa xác định
historical mean net {n} over {n} sessions (validated) => lợi nhuận ròng trung bình lịch sử {n} trong {n} phiên (đã kiểm chứng)
not shown: this decision is not validated yet => không hiển thị: quyết định này chưa được kiểm chứng
Executed trades (prints), NOT orders. Order flow / order book are not available on Alpaca Basic. => Giao dịch đã khớp (prints), KHÔNG phải lệnh đặt. Gói Alpaca Basic không có dòng lệnh / sổ lệnh.
Buy/sell pressure is ESTIMATED from OHLCV (close location, CMF), not measured order flow. => Áp lực mua/bán được ƯỚC TÍNH từ OHLCV (vị trí giá đóng cửa, CMF), không phải dòng lệnh đo thực tế.
References from ATR and recent levels, not forecasts. Targets are scenarios, never certain. => Mức tham khảo từ ATR và các mức giá gần đây, không phải dự báo. Mục tiêu chỉ là kịch bản, không bao giờ chắc chắn.
SELL signal expired, but no evidence to HOLD: not evaluable => Tín hiệu SELL đã hết hạn nhưng không có bằng chứng để HOLD: không đánh giá được
holding evidence weaker but above the exit threshold => bằng chứng nắm giữ yếu đi nhưng vẫn trên ngưỡng thoát
weakening ({n}/{n} confirmations to exit): {s} => đang suy yếu ({n}/{n} lần xác nhận để thoát): {s}
positive holding evidence faded => bằng chứng tích cực để nắm giữ đã mờ dần
no clear evidence either way: shown in Portfolio only => chưa có bằng chứng rõ ràng theo hướng nào: chỉ hiện trong Danh mục
BUY evidence weaker but above the exit threshold => bằng chứng BUY yếu đi nhưng vẫn trên ngưỡng thoát
BUY conditions no longer fully met => điều kiện BUY không còn được đáp ứng đầy đủ
manually tracked (no automatic signal) => theo dõi thủ công (không có tín hiệu tự động)
potential faded => tiềm năng đã mờ dần
delayed intraday price {n} below invalidation level {n} => giá trong phiên (chậm) {n} dưới mức vô hiệu {n}
no longer evaluated => không còn được đánh giá
position fully sold (portfolio) => vị thế đã bán hết (danh mục)
EXPERIMENTAL heuristic ranks 0-100, not probabilities; not validated => Xếp hạng heuristic THỬ NGHIỆM 0-100, không phải xác suất; chưa kiểm chứng
rising 20-day trend with higher lows => xu hướng 20 ngày đi lên với các đáy cao dần
below the 20-day average => dưới trung bình 20 ngày
NOT VALIDATED (research label) => CHƯA KIỂM CHỨNG (nhãn nghiên cứu)
re-evaluated each session; liquidity/price/risk must improve => đánh giá lại mỗi phiên; thanh khoản/giá/rủi ro cần cải thiện
a close above the gap-day high would void the failure => giá đóng cửa trên đỉnh của ngày gap sẽ huỷ tín hiệu thất bại
a close back above the 20-day average voids it => giá đóng cửa trở lại trên trung bình 20 ngày sẽ huỷ nó
a close back above the 20-day average without distribution clears it => giá đóng cửa trở lại trên trung bình 20 ngày mà không có phân phối sẽ xoá nó
a close below the 20-day average invalidates it => giá đóng cửa dưới trung bình 20 ngày sẽ làm nó mất hiệu lực
watch only; no setup yet => chỉ theo dõi; chưa có thiết lập
score is a heuristic rank, not a probability => điểm là thứ hạng heuristic, không phải xác suất
Wait for consolidation or a pullback toward SMA20; avoid chasing. => Chờ tích luỹ hoặc giá điều chỉnh về gần SMA20; tránh mua đuổi.
Daily candidates, {n}-session hold => Ứng viên hằng ngày, giữ {n} phiên
no state => chưa có trạng thái
Relative volume (RVOL, 20 sessions) => Khối lượng tương đối (RVOL, 20 phiên)
(tight) => (hẹp)
Liquidity (avg20 $ volume) => Thanh khoản (giá trị giao dịch TB 20 phiên, $)
Notifications for watchlist stocks only: Settings → Monitoring & alerts → Watchlist only. => Chỉ nhận thông báo cho mã trong danh sách theo dõi: Cài đặt → Theo dõi & cảnh báo → Chỉ danh sách theo dõi.
Generated by the server from delayed SIP data — not realtime. => Do máy chủ tạo từ dữ liệu SIP chậm — không phải thời gian thực.
Daily summary: {n} daily-candidate notices (Info) are hidden. Turn off "Important only" to list them. => Tóm tắt hằng ngày: đang ẩn {n} thông báo ứng viên hằng ngày (Thông tin). Tắt "Chỉ quan trọng" để xem.
Daily ranking with an explainable score · intraday top 10 · RVOL, volume spike, buy/sell pressure estimate, momentum, CMF, MFI, A/D, breakout, gap · charts · watchlist · alerts · historical signal analysis. => Xếp hạng hằng ngày với điểm số giải thích được · top 10 trong phiên · RVOL, đột biến khối lượng, ước tính áp lực mua/bán, động lượng, CMF, MFI, A/D, bứt phá, gap · biểu đồ · danh sách theo dõi · cảnh báo · phân tích tín hiệu lịch sử.
Candlestick and volume chart, {n} of {n} bars. Drag to read each bar, two fingers to zoom and pan. => Biểu đồ nến và khối lượng, {n}/{n} nến. Kéo một ngón để xem từng nến, hai ngón để phóng to và di chuyển.
{n}/{n} bars · delayed SIP => {n}/{n} nến · SIP chậm
{n} of {n} shown. => Hiển thị {n}/{n}.
Being measured: needs at least 10 earlier sessions for comparison (has {n}). => Đang đo: cần ít nhất 10 phiên trước để so sánh (hiện có {n}).
Detected {n} min after the 5-min bar closed (delayed SIP + scan cadence) => Phát hiện {n} phút sau khi nến 5 phút đóng (SIP chậm + chu kỳ quét)
Vietnamese: server reasons with numbers are now translated, and words are no longer broken by partial translation => Tiếng Việt: các lý do có số liệu từ máy chủ nay đã được dịch, và chữ không còn bị cắt nửa chừng khi dịch
Idea and setup reasons are shown in full instead of being cut off with … => Lý do của ý tưởng và thiết lập được hiện đầy đủ, không còn bị cắt bằng dấu …
Chase-risk panel on the stock screen: price vs 20-day average, distance, ATR extension and a LOW/MEDIUM/HIGH caution band => Bảng rủi ro mua đuổi trên màn hình cổ phiếu: giá so với trung bình 20 ngày, khoảng cách, mức kéo căng ATR và mức cảnh báo THẤP/TRUNG BÌNH/CAO
Long-press to select and copy text; shorter Ideas tab title; more Vietnamese texts => Nhấn giữ để chọn và sao chép chữ; tiêu đề tab Ý tưởng ngắn hơn; thêm nhiều nội dung tiếng Việt
Download & install\s => Tải và cài đặt\s
Update now to\s => Cập nhật ngay lên\s
Chart: drag with one finger to read the date/time, open, high, low, close, change and volume of each bar; two fingers to zoom and pan => Biểu đồ: kéo một ngón để xem ngày/giờ, giá mở, cao, thấp, đóng cửa, % thay đổi và khối lượng của từng nến; hai ngón để phóng to và di chuyển
Install again\s => Cài lại\s
Downloading…\s => Đang tải…\s
Download in browser => Tải bằng trình duyệt
Later => Để sau
Allow "Install unknown apps" for NASDAQ Scanner in the screen that opened, then come back and tap Update now again. => Hãy bật "Cài ứng dụng không rõ nguồn" cho NASDAQ Scanner ở màn hình vừa mở, rồi quay lại và bấm Cập nhật ngay lần nữa.
Android's installer is open: tap Update. Your data and sign-in are kept. => Trình cài đặt Android đã mở: bấm Cập nhật. Dữ liệu và đăng nhập được giữ nguyên.
Update failed:\s => Cập nhật lỗi:\s
. Use Download in browser instead. => . Hãy dùng Tải bằng trình duyệt.
. The new version installs over it; data and sign-in are kept. => . Bản mới cài đè lên; dữ liệu và đăng nhập được giữ nguyên.
The app now finds and installs new versions by itself: Update now downloads the signed APK, checks it and opens Android's installer => App tự tìm và cài bản mới: Cập nhật ngay sẽ tải APK đã ký, kiểm tra rồi mở trình cài đặt của Android
When an update is available, a clear Download & install button downloads the new signed APK directly => Khi có bản cập nhật, nút Tải và cài đặt rõ ràng sẽ tải thẳng file APK đã ký của bản mới
Web dashboard accounts => Tài khoản trang web
Accounts for signing in to the web dashboard. This app's access token has full rights, so you can manage them here. => Tài khoản để đăng nhập trang web. Mã truy cập của app có toàn quyền nên bạn quản lý tài khoản ngay tại đây.
Load accounts => Tải danh sách tài khoản
No accounts yet. => Chưa có tài khoản nào.
Create account => Tạo tài khoản
Username => Tên đăng nhập
Password => Mật khẩu
New password => Mật khẩu mới
Show => Hiện
Admin (full rights) => Quản trị (toàn quyền)
Member => Thành viên
Change password => Đổi mật khẩu
Account created => Đã tạo tài khoản
Password changed => Đã đổi mật khẩu
Account deleted => Đã xoá tài khoản
Delete this account? It is signed out immediately. => Xoá tài khoản này? Tài khoản sẽ bị đăng xuất ngay.
Last sign-in => Đăng nhập gần nhất
never => chưa
Test notification => Gửi thông báo thử
Test critical alert => Thử cảnh báo khẩn
Sends one sample notification with the sound / vibration chosen above. Phone silent or Do Not Disturb mode can still mute it. => Gửi một thông báo mẫu với âm thanh / rung đã chọn ở trên. Nếu điện thoại đang ở chế độ im lặng hoặc Không làm phiền thì vẫn có thể không kêu.
Test notification sent => Đã gửi thông báo thử
Test: alert => Thử: cảnh báo
Test: critical alert => Thử: cảnh báo khẩn
This is a test notification. No stock alert. => Đây là thông báo thử, không phải cảnh báo cổ phiếu.
""".trimIndent()
