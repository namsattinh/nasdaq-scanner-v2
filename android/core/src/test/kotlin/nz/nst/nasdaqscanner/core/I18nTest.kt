package nz.nst.nasdaqscanner.core

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class I18nTest {
    @After fun reset() { I18n.lang = I18n.VI }

    @Test fun tableParsesWithoutDuplicates() { assertTrue(I18n.size() > 300) }

    @Test fun exactAndPhraseAndPassthrough() {
        I18n.lang = I18n.VI
        assertEquals("Danh mục", I18n.t("Portfolio"))
        assertEquals("Chi tiết rủi ro mua đuổi", I18n.t("Chase-risk breakdown"))
        assertEquals("Mức rủi ro: CAO", I18n.t("Risk: HIGH"))
        assertEquals("Giá hiện tại", I18n.t("Current price"))
        assertEquals("Trung bình 20 ngày (SMA20)", I18n.t("20-day average (SMA20)"))
        assertEquals("Cập nhật 01/12 10:25 · giá chậm khoảng 20 phút · ",
            I18n.t("Updated 01/12 10:25 · prices delayed about 20 min · "))
        assertEquals("Máy chủ: https://x", I18n.t("Server: https://x"))
        // single words inside other text are never replaced; tickers and numbers pass through
        assertEquals("SYNE 34.92", I18n.t("SYNE 34.92"))
        assertEquals("Price closed higher", I18n.t("Price closed higher"))
        assertEquals("Giá vốn bình quân", I18n.t("Average cost"))
        assertEquals("Khoảng 2.1× buyers", I18n.t("About 2.1× buyers"))
        assertEquals("Trong phiên (tối đa 5)", I18n.t("Intraday (top 5)"))
        assertEquals("RVOL khung giờ 2.1×", I18n.t("slot RVOL 2.1×"))
        assertEquals("Ý tưởng", I18n.t("idea"))
        assertEquals("Ý tưởng", I18n.t("Ideas"))
        assertEquals("Giá gần nhất $12.50", I18n.t("Last price $12.50"))
        assertEquals("Dữ liệu đến 2026-12-04", I18n.t("Data up to 2026-12-04"))
        assertEquals("Mã tăng giá hôm nay", I18n.t("Stocks up today"))
        assertEquals("Trước giờ mở cửa", I18n.t("Pre-open"))
        assertEquals(
            "dấu hiệu dòng tiền âm (CMF20); giá tăng quá xa trên trung bình 20 ngày (rủi ro mua đuổi)",
            I18n.t("negative money flow proxy (CMF20); price stretched far above its 20-day average (chase risk)")
        )
        assertEquals("điểm rủi ro 60/100; thanh khoản thấp (TB $2.5 triệu USD/ngày)",
            I18n.t("risk score 60/100; low liquidity (avg $2.5M/day)"))
    }

    @Test fun englishIsUnchanged() {
        I18n.lang = I18n.EN
        assertEquals("Portfolio", I18n.t("Portfolio"))
    }

    @Test fun keptSpacesAndNoTemplateLeftovers() {
        assertEquals(" · dữ liệu cũ", I18n.t(" · data old"))
        I18n.LANGUAGES.forEach { assertTrue(it.second.isNotBlank()) }
    }

    @Test fun phrasesNeverSplitWordsAndMidSentenceCase() {
        I18n.lang = I18n.VI
        // "weak close" must not be replaced inside "weak closes" (was "giá đóng cửa yếus")
        assertEquals("dấu hiệu phân phối (nhiều phiên đóng cửa yếu với khối lượng cao)",
            I18n.t("distribution proxy (high-volume weak closes)"))
        assertTrue(!I18n.t("three weak closes in a row").contains("yếus"))
        // a capitalised translation is lower-cased mid-sentence (was "above the Trung bình 20 ngày")
        assertEquals("trên trung bình 20 ngày, có bằng chứng tăng", I18n.t("above the 20-day average with bullish evidence"))
        assertEquals("Trung bình 20 ngày", I18n.t("20-day average"))
    }

    @Test fun numericAndTextTemplates() {
        I18n.lang = I18n.VI
        assertEquals("số giao dịch đã khớp gấp 2.3 lần mức thường của 20 phiên; giá dưới trung bình 20 ngày",
            I18n.t("executed trades 2.3x the 20-session norm; price below its 20-day average"))
        assertEquals("vị thế đang lãi +12% và giá đã tăng quá xa (rủi ro mua đuổi)",
            I18n.t("position up +12% and price stretched (chase risk)"))
        assertEquals("đang suy yếu (2/3 lần xác nhận để thoát): điều kiện BUY không còn được đáp ứng đầy đủ",
            I18n.t("weakening (2/3 confirmations to exit): BUY conditions no longer fully met"))
        assertEquals("giá trong phiên (chậm) \$12.40 dưới mức vô hiệu \$12.95",
            I18n.t("delayed intraday price \$12.40 below invalidation level \$12.95"))
        assertEquals("Ứng viên hằng ngày, giữ 5 phiên", I18n.t("Daily candidates, 5-session hold"))
        assertEquals("Tóm tắt hằng ngày: đang ẩn 7 thông báo ứng viên hằng ngày (Thông tin). Tắt \"Chỉ quan trọng\" để xem.",
            I18n.t("Daily summary: 7 daily-candidate notices (Info) are hidden. Turn off \"Important only\" to list them."))
        assertEquals("Chờ tích luỹ hoặc giá điều chỉnh về gần SMA20; tránh mua đuổi.",
            I18n.t("Wait for consolidation or a pullback toward SMA20; avoid chasing."))
        I18n.lang = I18n.EN
        assertEquals("research state CHASE RISK", I18n.t("research state CHASE RISK"))
    }
}
