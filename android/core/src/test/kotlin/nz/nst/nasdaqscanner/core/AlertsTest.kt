package nz.nst.nasdaqscanner.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalTime

class AlertsTest {
    private fun alert(id: Long, sym: String = "AAA", kind: String = "intraday_volume", rvol: Double? = 4.0,
                      spike: Double? = 3.0, quality: String = "normal", suppressed: Boolean = false) = Alert(
        id = id, createdAt = "2026-11-27T15:00:00Z", symbol = sym, kind = kind, score = rvol, quality = quality,
        suppressed = suppressed,
        details = JsonObject(buildMap {
            rvol?.let { put("rvol_slot", JsonPrimitive(it)) }; spike?.let { put("spike", JsonPrimitive(it)) }
        }))

    @Test fun severityRules() {
        assertEquals(Severity.WARNING, AlertRules.severity(alert(1)))
        assertEquals(Severity.CRITICAL, AlertRules.severity(alert(1, rvol = 8.0)))
        assertEquals(Severity.CRITICAL, AlertRules.severity(alert(1, spike = 6.5)))
        assertEquals(Severity.WARNING, AlertRules.severity(alert(1, rvol = 9.0, quality = "low_price")))
        assertEquals(Severity.INFO, AlertRules.severity(alert(1, kind = "daily_candidate")))
        assertEquals(Severity.INFO, AlertRules.severity(alert(1, kind = "something_new")))
        val setup = alert(1, kind = "setup", rvol = null, spike = null).copy(
            details = JsonObject(mapOf("state" to JsonPrimitive("FAILED SETUP"))))
        assertEquals(Severity.WARNING, AlertRules.severity(setup)); assertEquals("FAILED SETUP", AlertRules.setupState(setup))
        // Missing details fall back to the alert score for intraday RVOL; null stays WARNING (never "critical by default").
        assertEquals(Severity.WARNING, AlertRules.severity(alert(1, rvol = null, spike = null).copy(score = null)))
    }

    @Test fun quietHoursWrapMidnight() {
        assertTrue(AlertRules.inQuietHours(LocalTime.of(23, 0), 22 * 60, 7 * 60))
        assertTrue(AlertRules.inQuietHours(LocalTime.of(6, 59), 22 * 60, 7 * 60))
        assertFalse(AlertRules.inQuietHours(LocalTime.of(7, 0), 22 * 60, 7 * 60))
        assertTrue(AlertRules.inQuietHours(LocalTime.of(12, 30), 12 * 60, 13 * 60))
        assertFalse(AlertRules.inQuietHours(LocalTime.of(13, 0), 12 * 60, 13 * 60))
        assertFalse(AlertRules.inQuietHours(LocalTime.of(13, 0), 600, 600))
    }

    @Test fun notificationDecision() {
        val s = AlertSettings(notificationsEnabled = true, cooldownMinutes = 30)
        val day = LocalTime.of(10, 0); val night = LocalTime.of(23, 0)
        assertNull(AlertRules.skipReason(alert(1), s, day, 10_000, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.SUPPRESSED, AlertRules.skipReason(alert(1, suppressed = true), s, day, 0, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.KIND, AlertRules.skipReason(alert(1, kind = "daily_candidate"), s, day, 0, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.QUIET, AlertRules.skipReason(alert(1), s, night, 0, emptySet(), emptyMap()))
        assertNull(AlertRules.skipReason(alert(1, rvol = 9.0), s, night, 0, emptySet(), emptyMap()))   // critical bypass
        assertEquals(AlertRules.Skip.QUIET,
            AlertRules.skipReason(alert(1, rvol = 9.0), s.copy(criticalBypassesQuiet = false), night, 0, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.SEVERITY,
            AlertRules.skipReason(alert(1), s.copy(minSeverity = Severity.CRITICAL), day, 0, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.THRESHOLD, AlertRules.skipReason(alert(1), s.copy(minRvolSlot = 5.0), day, 0, emptySet(), emptyMap()))
        assertEquals(AlertRules.Skip.WATCHLIST, AlertRules.skipReason(alert(1), s.copy(watchlistOnly = true), day, 0, setOf("BBB"), emptyMap()))
        assertNull(AlertRules.skipReason(alert(1), s.copy(watchlistOnly = true), day, 0, setOf("AAA"), emptyMap()))
        assertEquals(AlertRules.Skip.COOLDOWN, AlertRules.skipReason(alert(1), s, day, 1_000 + 29 * 60, emptySet(), mapOf("AAA" to 1_000L)))
        assertNull(AlertRules.skipReason(alert(1), s, day, 1_000 + 30 * 60, emptySet(), mapOf("AAA" to 1_000L)))
        assertNull(AlertRules.skipReason(alert(1, kind = "daily_candidate"), s.copy(includeDaily = true, minSeverity = Severity.INFO),
            day, 0, emptySet(), emptyMap()))
    }

    @Test fun newSinceOrdered() {
        val got = AlertRules.newSince(listOf(alert(5), alert(3), alert(7), alert(2)), 3)
        assertEquals(listOf(5L, 7L), got.map { it.id })
    }

    @Test fun readState() {
        val a = listOf(alert(1), alert(2), alert(3, suppressed = true))
        var r = ReadState()
        assertEquals(2, r.unread(a))
        r = r.markRead(2)
        assertTrue(r.isRead(2)); assertEquals(1, r.unread(a))
        r = r.markAllRead(a)
        assertEquals(0, r.unread(a)); assertEquals(3, r.readUpTo); assertTrue(r.readIds.isEmpty())
        val back = ReadState.decode(ReadState(10, setOf(12, 15)).encode())
        assertEquals(ReadState(10, setOf(12, 15)), back)
        assertEquals(ReadState(), ReadState.decode("garbage"))
        var big = ReadState(); for (i in 1..700L) big = big.markRead(i)
        assertTrue(big.readIds.size <= ReadState.MAX_IDS)
    }

    @Test fun versionsAndUpdateStatus() {
        val base = "https://github.com/namsattinh/nasdaq-scanner-v2/releases/"
        assertEquals(base + "download/android-v0.9.3/nasdaq-scanner-0.9.3.apk",
            Versions.apkUrl(AndroidRelease("0.9.3", releaseUrl = base + "tag/android-v0.9.3")))
        assertNull(Versions.apkUrl(AndroidRelease("0.9.3", releaseUrl = base + "tag/android-v0.9.2")))  // mismatch
        assertNull(Versions.apkUrl(AndroidRelease("0.9.3", releaseUrl = "https://evil.example/releases/tag/android-v0.9.3")))
        assertEquals(0, Versions.compare("0.4.0", "v0.4.0"))
        assertTrue(Versions.compare("0.4.0-debug", "0.10.0")!! < 0)
        assertNull(Versions.compare("0.1.0-dev", "x"))
        val url = Versions.RELEASE_URL_PREFIX + "tag/android-v0.5.0"
        val r = AndroidRelease(latestVersion = "0.5.0", releaseUrl = url, minSupportedVersion = "0.2.0")
        assertEquals(Versions.Status.UPDATE_AVAILABLE, Versions.status("0.4.0", r))
        assertEquals(Versions.Status.UP_TO_DATE, Versions.status("0.5.0", r))
        assertEquals(Versions.Status.UP_TO_DATE, Versions.status("0.6.0", r))
        assertEquals(Versions.Status.UPDATE_REQUIRED, Versions.status("0.1.0", r))
        assertEquals(Versions.Status.UNKNOWN, Versions.status("0.4.0", r.copy(releaseUrl = "https://evil.example/app.apk")))
        assertEquals(Versions.Status.UNKNOWN, Versions.status("0.4.0", null))
    }

    @Test fun parsesBackendAppLatest() {
        val json = java.io.File("../../scanner/app_release.json").readText()
        val wrapped = """{"android": ${ScannerJson.parseToJsonElement(json).let { (it as JsonObject)["android"] }}, "backend_version": "0.9.0"}"""
        val r = ScannerJson.decodeFromString(AppLatestResponse.serializer(), wrapped)
        assertTrue(r.android!!.releaseUrl.startsWith(Versions.RELEASE_URL_PREFIX))
        assertEquals("0.9.0", r.backendVersion)
        val st = ScannerJson.encodeToString(AlertSettings.serializer(), AlertSettings())
        assertEquals(AlertSettings(), ScannerJson.decodeFromString(AlertSettings.serializer(), st))
    }
}

class ChartViewportTest {
    @Test fun viewportZoomPanClamp() {
        val v = Viewport.initial(300)
        assertEquals(Viewport(180, 120, 300), v)
        assertEquals(Viewport(180, 120, 300), v.pan(+50))                // already at the newest bar
        assertEquals(Viewport(0, 120, 300), v.pan(-1000))
        val z = v.zoom(2f, 1f)                                           // zoom in, anchored at the right edge
        assertEquals(60, z.count); assertEquals(300, z.end)
        assertEquals(Viewport.MIN_BARS, v.zoom(100f).count)
        assertEquals(300, v.zoom(0.01f).count)
        assertEquals(Viewport(0, 5, 5), Viewport.initial(5))
        assertEquals(185, v.indexAt(5f * 10f + 1f, 1200f))               // 10 px per bar
        assertNull(v.indexAt(-1f, 1200f))
        assertEquals(299, v.indexAt(1200f, 1200f))
    }

    @Test fun smaAndSessionVwap() {
        val s = Overlays.sma(listOf(1.0, 2.0, 3.0, 4.0), 2)
        assertEquals(listOf(null, 1.5, 2.5, 3.5), s)
        fun b(d: String, vwap: Double?, v: Long) = PriceBar(ts = "${d}T15:00:00Z", sessionDate = d, open = 1.0, high = 1.0,
            low = 1.0, close = 1.0, volume = v, vwap = vwap)
        val w = Overlays.sessionVwap(listOf(b("2026-11-27", null, 100), b("2026-11-27", 10.0, 100), b("2026-11-27", 20.0, 300),
            b("2026-11-30", 5.0, 0), b("2026-11-30", 6.0, 10)))
        // bar 1 has no feed VWAP -> typical price 1.0 (same rule as the backend); zero-volume bar adds nothing
        assertEquals(listOf(1.0, 5.5, 14.2, null, 6.0), w.map { it?.let { v -> Math.round(v * 1e6) / 1e6 } })
    }
}
