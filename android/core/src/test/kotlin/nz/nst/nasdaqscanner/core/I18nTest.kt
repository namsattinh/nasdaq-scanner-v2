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
        assertEquals("Cập nhật 01/12 10:25 · giá chậm khoảng 20 phút · ",
            I18n.t("Updated 01/12 10:25 · prices delayed about 20 min · "))
        assertEquals("Máy chủ: https://x", I18n.t("Server: https://x"))
        // single words inside other text are never replaced; tickers and numbers pass through
        assertEquals("SYNE 34.92", I18n.t("SYNE 34.92"))
        assertEquals("Price closed higher", I18n.t("Price closed higher"))
        assertEquals("Giá vốn bình quân", I18n.t("Average cost"))
    }

    @Test fun englishIsUnchanged() {
        I18n.lang = I18n.EN
        assertEquals("Portfolio", I18n.t("Portfolio"))
    }

    @Test fun keptSpacesAndNoTemplateLeftovers() {
        assertEquals(" · dữ liệu cũ", I18n.t(" · data old"))
        I18n.LANGUAGES.forEach { assertTrue(it.second.isNotBlank()) }
    }
}
