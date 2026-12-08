package nz.nst.nasdaqscanner.core

import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FlashTrackerTest {
    private fun row(sym: String, price: Double?, rvol: Double? = 2.0) = ResultRow(symbol = sym, price = price, rvol = rvol)

    @Test fun firstLoadNeverFlashes() {
        val f = FlashTracker()
        assertTrue(f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 10.0)), false)).isEmpty())
    }

    @Test fun upDownAndUnchanged() {
        val f = FlashTracker()
        f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 10.0), row("BBB", 5.0)), false))
        val out = f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 10.5), row("BBB", 4.0)), false))
        assertEquals(FlashTracker.Dir.UP, out["AAA|price"])
        assertEquals(FlashTracker.Dir.DOWN, out["BBB|price"])
        assertFalse(out.containsKey("AAA|rvol"))                       // unchanged: no flash
    }

    @Test fun orderAndFilterChangesDoNotFlash() {
        val f = FlashTracker()
        f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 10.0), row("BBB", 5.0)), false))
        // same data, different order and a row filtered out: keyed by symbol+metric -> nothing flashes
        assertTrue(f.update(FlashTracker.rowSnapshot(listOf(row("BBB", 5.0)), false)).isEmpty())
        assertTrue(f.update(FlashTracker.rowSnapshot(listOf(row("BBB", 5.0), row("AAA", 10.0)), false)).isEmpty())
    }

    @Test fun nullTransitionsDoNotFlash() {
        val f = FlashTracker()
        f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 10.0)), false))
        assertTrue(f.update(FlashTracker.rowSnapshot(listOf(row("AAA", null)), false)).isEmpty())
        assertTrue(f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 12.0)), false)).isEmpty())  // null -> value
        assertEquals(FlashTracker.Dir.UP, f.update(FlashTracker.rowSnapshot(listOf(row("AAA", 13.0)), false))["AAA|price"])
    }
}

class RefreshPolicyTest {
    @Test fun defaultsBoundsAndBackoff() {
        val p = RefreshPolicy()
        assertEquals(30, p.intervalSeconds)
        p.intervalSeconds = 5; assertEquals(15, p.intervalSeconds)                 // never below 15 s
        p.intervalSeconds = 30
        p.onFailure(); assertEquals(60, p.nextDelaySeconds())
        p.onFailure(); assertEquals(120, p.nextDelaySeconds())
        repeat(8) { p.onFailure() }; assertEquals(300, p.nextDelaySeconds())      // capped at 5 min
        p.onSuccess(); assertEquals(30, p.nextDelaySeconds())
    }

    @Test fun noOverlappingRequestsPerTarget() {
        val p = RefreshPolicy()
        assertTrue(p.shouldStart("ranking")); assertFalse(p.shouldStart("ranking"))
        assertTrue(p.shouldStart("market"))
        p.finished("ranking"); assertTrue(p.shouldStart("ranking"))
    }

    @Test fun releaseNotesNewestFirst() {
        assertEquals("0.9.7", ReleaseNotes.ALL.first().version)
        val v = ReleaseNotes.ALL.map { e -> e.version.split('.').map { it.toInt() }.let { it[0] * 10000 + it[1] * 100 + it[2] } }
        assertEquals(v.sortedDescending(), v)
    }
}

class EtagTest {
    @Test fun conditionalGetReusesBodyOn304() = runTest {
        val s = MockWebServer(); s.start()
        val api = ScannerApi(s.url("/").toString(), { "tok" }, allowCleartextForTests = true)
        s.enqueue(MockResponse().setBody("""{"watchlist":[{"symbol":"AAA"}]}""").setHeader("ETag", "\"v1\""))
        assertEquals("AAA", (api.watchlist() as ApiResult.Success).value.watchlist.single().symbol)
        assertEquals(null, s.takeRequest().getHeader("If-None-Match"))
        s.enqueue(MockResponse().setResponseCode(304).setHeader("ETag", "\"v1\""))
        assertEquals("AAA", (api.watchlist() as ApiResult.Success).value.watchlist.single().symbol)
        assertEquals("\"v1\"", s.takeRequest().getHeader("If-None-Match"))
        assertEquals(1, api.notModifiedCount)
        s.shutdown()
    }
}

class BacktestModelTest {
    @Test fun parsesRealBackendReport() {
        // Fixture produced by the Python engine on SYNTHETIC data (scanner.cli backtest on seed-synthetic).
        val text = javaClass.getResource("/backtest_synthetic.json")!!.readText()
        val r = ScannerJson.decodeFromString(BacktestResponse.serializer(), text)
        val rep = r.report!!
        assertEquals("ok", r.run!!.status)
        assertEquals(listOf(1, 2, 3, 5, 10, 20), rep.holdingPeriods)
        assertTrue(rep.signalEvaluation.bySignal.isNotEmpty())
        assertTrue(rep.signalEvaluation.allEligible["5"]!!.n > 0)
        assertTrue(rep.signalEvaluation.distribution5d.counts.isNotEmpty())
        assertTrue(rep.scoreAnalysis.walkForward.containsKey("out_of_sample"))
        assertTrue(rep.limitations.first().contains("not a guarantee"))
        assertEquals(5, rep.config.hold)
    }
}
