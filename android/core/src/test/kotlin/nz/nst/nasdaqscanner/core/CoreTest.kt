package nz.nst.nasdaqscanner.core

import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

private const val TOKEN = "unit-test-token-not-a-secret"

// Shapes copied from the backend's JSON (snake_case, nulls for unavailable values).
private val RANKING_JSON = """
{"run":{"run_id":"daily-2026-11-25","kind":"daily","session_date":"2026-11-25","started_at":"x","finished_at":"y",
 "status":"ok","feed":"sip","realtime":false,"data_through":"2026-11-25T21:00:00Z",
 "stats":{"symbols_with_bar":3032,"eligible":1835,"candidates":53,"baseline_unavailable":15}},
 "total":2,"note":"score = heuristic rank 0-100 ...; not a probability of success",
 "rows":[
  {"run_id":"daily-2026-11-25","symbol":"HOT","rank":1,"is_candidate":1,"eligible":1,"price":11.0,"volume":1000000,
   "rvol":5.0,"change_pct":0.1,"avg20_volume":200000.0,"score_rank":1,
   "metrics":{"close_location":0.8,"cmf20":0.2,"mfi14":61.5,
     "signals":{"score_version":"1","gap_pct":0.04,"atr14_pct":0.03,"volume_z":null,"volume_acceleration":2.3,
       "avg20_dollar_volume":2000000.0,"breakout_up":true,"breakout_down":false,"trend_vs_sma20":0.1,"roc5":0.1,
       "price_acceleration":0.1,"consolidation_range_atr":1.5,"consolidating":true,"unusual_volume":null,
       "gap_up":true,"gap_down":false,"cmf20":0.2},
     "score":{"score":71.5,"direction":"up","components":{"rvol":25.0,"unusual_volume":null,"move":15.0},
       "coverage":0.9,"note":"score is a heuristic rank, not a probability"}}},
  {"run_id":"daily-2026-11-25","symbol":"MISS","rank":null,"is_candidate":0,"eligible":1,"price":null,"volume":10,
   "rvol":null,"change_pct":-0.05,"avg20_volume":null,"metrics":{}}
 ]}""".trimIndent()

private val INTRADAY_JSON = """
{"run":{"run_id":"intraday-x","kind":"intraday","session_date":"2026-11-27","feed":"sip","realtime":false,
 "data_through":"2026-11-27T15:00:00Z","stats":{"tracked":10,"with_data":9}},
 "tracked":[{"symbol":"HOT","rank":1,"session_date":"2026-11-25","selected_at":"x","reason":"daily candidate rank"}],
 "rows":[{"symbol":"HOT","rank":1,"is_candidate":0,"eligible":1,"price":11.2,"volume":50000,"rvol":3.4,
  "change_pct":0.01,"avg20_volume":200000.0,"metrics":{"bar_ts":"2026-11-27T14:55:00Z","slot_et":"09:55",
  "rvol_slot":3.4,"spike":2.1,"momentum_15m":0.01,"close_location":0.5,"cmf20":0.1,"mfi14":55.0,
  "ad_session":12345.0,"vwap":11.1,"price_vs_vwap":0.009,"feed":"sip"}}]}""".trimIndent()

class ApiTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ScannerApi
    private var token: String? = TOKEN

    @Before fun setUp() {
        server = MockWebServer(); server.start()
        api = ScannerApi(server.url("/").toString(), { token }, allowCleartextForTests = true)
    }

    @After fun tearDown() = server.shutdown()

    @Test fun parsesRankingWithNullsAndSendsBearer() = runTest {
        server.enqueue(MockResponse().setBody(RANKING_JSON))
        val r = api.ranking(limit = 50)
        val req = server.takeRequest()
        assertEquals("Bearer $TOKEN", req.getHeader("Authorization"))
        assertEquals("/api/ranking?limit=50&offset=0", req.path)
        val v = (r as ApiResult.Success).value
        assertEquals(2, v.rows.size)
        val hot = v.rows[0]
        assertTrue(hot.candidate)
        assertEquals(71.5, hot.score!!, 1e-9)
        assertEquals(true, hot.metrics.signals?.breakoutUp)
        assertNull(hot.metrics.signals?.volumeZ)                  // unavailable stays null, not 0
        assertNull(hot.metrics.score?.components?.get("unusual_volume"))
        assertEquals(1835, v.run!!.stats!!["eligible"].toString().toInt())
        val miss = v.rows[1]
        assertNull(miss.price); assertNull(miss.score); assertFalse(miss.candidate)
    }

    @Test fun webAccountsListCreatePasswordDeleteAndServerDetail() = runTest {
        server.enqueue(MockResponse().setBody("""{"accounts":[{"id":3,"username":"admin","role":"admin","created_at":"2026-12-08T06:00:00Z","created_by":"access-token","last_login_at":null}],"me":"access-token"}"""))
        val list = (api.webAccounts() as ApiResult.Success).value.accounts
        assertEquals("admin", list[0].username); assertEquals(3L, list[0].id); assertNull(list[0].lastLoginAt)
        server.takeRequest()
        server.enqueue(MockResponse().setResponseCode(201).setBody("""{"id":4}"""))
        assertTrue(api.createWebAccount(" bob ", "p w", "member") is ApiResult.Success)
        val c = server.takeRequest()
        assertEquals("POST", c.method); assertEquals("/api/accounts", c.path)
        assertEquals("""{"username":"bob","password":"p w","role":"member"}""", c.body.readUtf8())
        server.enqueue(MockResponse().setBody("""{"ok":true}"""))
        assertTrue(api.setWebAccountPassword(4, "new") is ApiResult.Success)
        val p = server.takeRequest()
        assertEquals("/api/accounts/4/password", p.path); assertEquals("""{"password":"new"}""", p.body.readUtf8())
        server.enqueue(MockResponse().setResponseCode(400).setBody("""{"detail":"Tên đăng nhập đã tồn tại"}"""))
        val f = api.createWebAccount("bob", "x", "member") as ApiResult.Failure
        assertEquals("Tên đăng nhập đã tồn tại", f.message)
        server.takeRequest()
        server.enqueue(MockResponse().setResponseCode(500).setBody("oops"))
        assertEquals("Server error 500", (api.deleteWebAccount(4) as ApiResult.Failure).message)
        assertEquals("DELETE", server.takeRequest().method)
    }

    @Test fun parsesIntradayIncludingMomentumAndVwap() = runTest {
        server.enqueue(MockResponse().setBody(INTRADAY_JSON))
        val v = (api.intraday() as ApiResult.Success).value
        val m = v.rows.single().metrics
        assertEquals(0.01, m.momentum15m!!, 1e-12)
        assertEquals(11.1, m.vwap!!, 1e-12)
        assertEquals("09:55", m.slotEt)
        assertEquals("HOT", v.tracked.single().symbol)
    }

    @Test fun unauthorizedAndMissingTokenAndServerError() = runTest {
        server.enqueue(MockResponse().setResponseCode(401))
        assertEquals(ApiResult.Unauthorized, api.market())
        token = null
        assertEquals(ApiResult.Unauthorized, api.market())          // no request without a token
        assertEquals(1, server.requestCount)
        token = TOKEN
        server.enqueue(MockResponse().setResponseCode(503))
        val f = api.market() as ApiResult.Failure
        assertEquals(503, f.httpCode)
        server.enqueue(MockResponse().setBody("<html>not json</html>"))
        assertTrue(api.market() is ApiResult.Failure)
    }

    @Test fun offlineErrorNeverContainsTokenOrUrl() = runTest {
        server.shutdown()
        val r = api.market()
        assertTrue(r is ApiResult.Offline)
        val msg = (r as ApiResult.Offline).reason
        assertFalse(msg.contains(TOKEN)); assertFalse(msg.contains("http"))
    }

    @Test fun writesUseJsonBodies() = runTest {
        server.enqueue(MockResponse().setBody("""{"symbol":"AAA"}"""))
        assertEquals(ApiResult.Success(Unit), api.addWatch(" aaa ", "note"))
        val req = server.takeRequest()
        assertEquals("POST", req.method); assertEquals("/api/watchlist", req.path)
        assertEquals("""{"symbol":"AAA","note":"note"}""", req.body.readUtf8())
        server.enqueue(MockResponse().setBody("""{"symbol":"AAA"}"""))
        api.removeWatch("aaa")
        assertEquals("DELETE", server.takeRequest().method)
        server.enqueue(MockResponse().setBody("""{"id":5,"suppressed":true}"""))
        api.suppressAlert(5, true)
        assertEquals("""{"suppressed":true}""", server.takeRequest().body.readUtf8())
    }

    @Test fun verifyTokenUsesGivenTokenOnly() = runTest {
        token = null
        server.enqueue(MockResponse().setBody("""{"server_time_utc":"2026-11-26T00:00:00Z","market":{"state":"closed"},
            "data":{"feed":"sip","realtime":false,"feed_delay_minutes":20}}"""))
        val r = api.verifyToken("candidate-token")
        assertTrue(r is ApiResult.Success)
        assertEquals("Bearer candidate-token", server.takeRequest().getHeader("Authorization"))
    }

    @Test fun httpsIsEnforcedForRealBackends() {
        try {
            ScannerApi("http://example.com", { TOKEN }); fail("cleartext must be refused")
        } catch (e: IllegalArgumentException) { /* expected */ }
        ScannerApi(ScannerApi.DEFAULT_BASE_URL, { TOKEN })
    }
}

class FilterTest {
    private fun row(sym: String, price: Double?, rvol: Double?, chg: Double?, score: Double?, cand: Boolean = false,
                    breakout: Boolean? = null, dv: Double? = null) = ResultRow(
        symbol = sym, price = price, rvol = rvol, changePct = chg, isCandidate = if (cand) 1 else 0, eligible = 1,
        metrics = Metrics(score = ScoreInfo(score = score), signals = Signals(breakoutUp = breakout, avg20DollarVolume = dv)))

    private val rows = listOf(
        row("AAA", 10.0, 5.0, 0.10, 80.0, cand = true, breakout = true, dv = 9e6),
        row("BBB", 3.0, 2.0, -0.06, 40.0, dv = 1e6),
        row("CCC", null, null, null, null),
        row("DDD", 50.0, 8.0, 0.02, 60.0, breakout = false, dv = 2e7),
    )

    @Test fun defaultSortsByScoreWithMissingLast() {
        assertEquals(listOf("AAA", "DDD", "BBB", "CCC"), ScanFilter().apply(rows).map { it.symbol })
    }

    @Test fun missingValuesNeverPassNumericFilters() {
        assertEquals(listOf("AAA", "DDD"), ScanFilter(minPrice = 5.0).apply(rows).map { it.symbol })
        assertEquals(listOf("DDD", "AAA"), ScanFilter(minRvol = 4.0, sort = ScanFilter.SortKey.RVOL).apply(rows).map { it.symbol })
        assertEquals(listOf("DDD", "AAA"), ScanFilter(minDollarVolume = 5e6, sort = ScanFilter.SortKey.PRICE).apply(rows).map { it.symbol })
    }

    @Test fun directionFlagsAndQuery() {
        assertEquals(listOf("BBB"), ScanFilter(direction = ScanFilter.Direction.DOWN).apply(rows).map { it.symbol })
        assertEquals(listOf("AAA"), ScanFilter(candidatesOnly = true).apply(rows).map { it.symbol })
        assertEquals(listOf("AAA"), ScanFilter(breakoutOnly = true).apply(rows).map { it.symbol })
        assertEquals(listOf("DDD"), ScanFilter(query = "d").apply(rows).map { it.symbol })
        assertEquals(2, ScanFilter(minPrice = 1.0, breakoutOnly = true).activeCount)
        assertEquals(listOf("AAA", "BBB", "DDD", "CCC"),
            ScanFilter(sort = ScanFilter.SortKey.ABS_CHANGE).apply(rows).map { it.symbol })
    }
}

class FormatAndChartTest {
    @Test fun formatsMissingAsDash() {
        assertEquals("—", Fmt.num(null)); assertEquals("—", Fmt.pct(null)); assertEquals("—", Fmt.int(null))
        assertEquals("+10.00%", Fmt.pct(0.1)); assertEquals("1,234.50", Fmt.num(1234.5)); assertEquals("2.00M", Fmt.compact(2e6))
    }

    @Test fun bothZonesShowsEtAndNz() {
        val s = Fmt.bothZones("2026-11-27T14:30:00Z", ZoneId.of("Pacific/Auckland"))
        assertEquals("27/11 09:30 ET · 28/11 03:30 NZ", s)
        assertEquals("—", Fmt.bothZones(null, ZoneId.of("UTC")))
        assertEquals(30L, Fmt.ageMinutes("2026-11-27T14:30:00Z", Instant.parse("2026-11-27T15:00:00Z")))
    }

    @Test fun freshnessBannerNeverSaysRealtime() {
        val m = MarketResponse("2026-11-27T15:00:00Z", market = MarketInfo(state = "open"),
            data = DataInfo(intradayLagMinutes = 25))
        assertTrue(Freshness.banner(m).contains("NOT realtime"))
        assertEquals(Freshness.Level.FRESH, Freshness.intradayLevel(m))
        assertEquals(Freshness.Level.STALE, Freshness.intradayLevel(m.copy(data = DataInfo(intradayLagMinutes = 200))))
        assertEquals(Freshness.Level.DELAYED_OK, Freshness.intradayLevel(m.copy(market = MarketInfo(state = "closed"))))
    }

    @Test fun candleGeometry() {
        val bars = listOf(
            PriceBar("a", open = 10.0, high = 12.0, low = 8.0, close = 11.0, volume = 100),
            PriceBar("b", open = 11.0, high = 11.0, low = 9.0, close = 9.5, volume = 50),
        )
        val l = ChartMath.layout(bars, 200f, 100f)!!
        assertEquals(2, l.candles.size)
        val (a, b) = l.candles
        assertTrue(a.up); assertFalse(b.up)
        assertEquals(50f, a.x, 1e-3f); assertEquals(150f, b.x, 1e-3f)
        assertTrue(a.wickTop < a.bodyTop && a.bodyBottom < a.wickBottom)    // high above body, low below
        assertTrue(a.volTop < b.volTop)                                     // larger volume = taller bar
        assertEquals(l.height - (l.height - l.volumeAreaTop), a.volTop, 1e-3f)
        assertNull(ChartMath.layout(emptyList(), 100f, 100f))
        val flat = ChartMath.layout(listOf(PriceBar("c", open = 1.0, high = 1.0, low = 1.0, close = 1.0, volume = 0)), 10f, 10f)!!
        assertTrue(flat.candles[0].bodyBottom - flat.candles[0].bodyTop >= 1f)
    }
}
