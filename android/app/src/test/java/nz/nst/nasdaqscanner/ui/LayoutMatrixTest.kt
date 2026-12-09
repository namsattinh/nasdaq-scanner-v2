package nz.nst.nasdaqscanner.ui

import android.app.Application
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.foundation.verticalScroll
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.MarketResponse
import nz.nst.nasdaqscanner.core.ScannerJson
import nz.nst.nasdaqscanner.core.SetupsResponse
import nz.nst.nasdaqscanner.core.WatchItem
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.ParameterizedRobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.time.Instant

/**
 * Renders the main screens with SYNTHETIC sample data at 320/360/393/412 dp and font scales 1.0/1.3/1.5/2.0,
 * dark theme, portrait (+ one landscape and light pass). Images: app/build/outputs/roborazzi (CI artifact).
 * These are Robolectric renders, not phone screenshots. A crash/exception in layout fails the test.
 */
@RunWith(ParameterizedRobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class LayoutMatrixTest(private val widthDp: Int, private val fontScale: Float, private val theme: String, private val land: Boolean) {
    @get:Rule val compose = createComposeRule()

    companion object {
        @JvmStatic
        @ParameterizedRobolectricTestRunner.Parameters(name = "w{0}_f{1}_{2}_land{3}")
        fun params(): List<Array<Any>> = buildList {
            for (w in listOf(320, 360, 393, 412)) for (f in listOf(1.0f, 1.3f, 1.5f, 2.0f)) add(arrayOf(w, f, "dark", false))
            add(arrayOf(360, 1.0f, "light", false))
            add(arrayOf(393, 1.0f, "dark", true))
        }
    }

    private lateinit var vm: AppViewModel

    @Before
    fun setUp() {
        val h = if (land) widthDp else 800
        val w = if (land) 800 else widthDp
        RuntimeEnvironment.setQualifiers("w${w}dp-h${h}dp-${if (land) "land" else "port"}-xxhdpi")
        RuntimeEnvironment.setFontScale(fontScale)
        vm = AppViewModel(ApplicationProvider.getApplicationContext<Application>())
        val now = Instant.parse("2026-11-27T16:00:00Z")
        vm.market.value = Load(ScannerJson.decodeFromString(MarketResponse.serializer(), MARKET), updatedAt = now)
        vm.setups.value = Load(ScannerJson.decodeFromString(SetupsResponse.serializer(), SETUPS), updatedAt = now)
        vm.watchlist.value = Load(listOf(WatchItem("SYNA", name = "Synthetic A Corp", lastClose = 32.4, lastSession = "2026-11-26"),
            WatchItem("SYNC", name = "Synthetic C Inc", lastClose = 16.3, lastSession = "2026-11-26")), updatedAt = now)
        vm.ideas.value = Load(ScannerJson.decodeFromString(nz.nst.nasdaqscanner.core.IdeasResponse.serializer(), IDEAS), updatedAt = now)
        vm.portfolio.value = Load(ScannerJson.decodeFromString(nz.nst.nasdaqscanner.core.PortfolioResponse.serializer(), PORTFOLIO), updatedAt = now)
        vm.alerts.value = Load(ScannerJson.decodeFromString(kotlinx.serialization.builtins.ListSerializer(Alert.serializer()), ALERTS),
            updatedAt = now)
        vm.webAccounts.value = Load(listOf(
            nz.nst.nasdaqscanner.core.WebAccount(1, "namsattinh", "admin", lastLoginAt = "2026-11-27T15:00:00Z"),
            nz.nst.nasdaqscanner.core.WebAccount(2, "a-rather-long-account-name-for-layout", "member")), updatedAt = now)
    }

    private fun shot(name: String, content: @androidx.compose.runtime.Composable () -> Unit) {
        compose.setContent { ScannerTheme(theme) { androidx.compose.material3.Surface { content() } } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/${name}_w${widthDp}_f${fontScale}_${theme}${if (land) "_land" else ""}.png")
    }

    @Test fun dashboard() = shot("dashboard") { MainScreen(vm) }
    @Test fun scannerOpportunities() { vm.scannerMode.value = ScannerMode.OPPORTUNITIES; vm.tab.value = Tab.SCANNER; shot("scanner") { MainScreen(vm) } }
    @Test fun portfolio() { vm.tab.value = Tab.PORTFOLIO; shot("portfolio") { MainScreen(vm) } }
    @Test fun ideas() { vm.tab.value = Tab.IDEAS; shot("ideas") { MainScreen(vm) } }
    @Test fun alerts() { vm.tab.value = Tab.ALERTS; shot("alerts") { MainScreen(vm) } }
    @Test fun webAccounts() = shot("webaccounts") {
        androidx.compose.foundation.layout.Column(androidx.compose.ui.Modifier.verticalScroll(androidx.compose.foundation.rememberScrollState())) {
            SectionCard("Connection & security") {
                MetricLine("Backend", "https://nst-nasdaq-scanner.duckdns.org")
                MetricLine("Access token", "stored encrypted (Android Keystore)")
            }
            WebAccountsGroup(vm)
        }
    }
    @Test fun settings() { vm.routes.value = listOf(Route.Settings); shot("settings") { MainScreen(vm) } }
}

private const val MARKET = """{"server_time_utc":"2026-11-27T16:00:00Z","version":"0.12.0",
 "market":{"state":"open","day_type":"early_close","early_close":true,"open_utc":"2026-11-27T14:30:00Z","close_utc":"2026-11-27T18:00:00Z","next_open_utc":"2026-11-30T14:30:00Z"},
 "data":{"feed":"sip","realtime":false,"feed_delay_minutes":20,"latest_daily_data_through":"2026-11-26T21:00:00Z","latest_intraday_data_through":"2026-11-27T15:35:00Z"}}"""

private const val SETUPS = """{"session_date":"2026-11-26","setup_version":"x1",
 "counts":{"BULLISH SETUP":1,"SETUP FORMING":1,"CHASE RISK":1,"FAILED SETUP":1,"EARLY WATCH":1,"AVOID":1},
 "rows":[
 {"symbol":"SYNA","state":"BULLISH SETUP","since":"2026-11-26","age":1,"bullish":70.4,"bearish":1.2,"risk":8,"strength":82,"price":32.4,"change_pct":0.0726,"rvol":4.4,"score":83.3,
  "detail":{"state":{"state":"BULLISH SETUP","supporting":["close above the 20-session high","positive money flow proxy (CMF20 from OHLCV, not order flow)"],"contradicting":[],"risks":[],"invalidation":"a close back below the breakout level invalidates it","invalidation_level":30.6,"unavailable_data":["quote/spread","float"],"validation":"NOT VALIDATED (research label)"}}},
 {"symbol":"SYNB","state":"SETUP FORMING","since":"2026-11-24","age":3,"bullish":52,"bearish":10,"risk":5,"strength":30,"price":21.1,"change_pct":0.004,"rvol":1.1,"score":30.2,
  "detail":{"state":{"state":"SETUP FORMING","supporting":["volatility contraction (ATR5 < 0.7 x ATR14)"],"contradicting":[],"risks":[]}}},
 {"symbol":"SYNC","state":"CHASE RISK","since":"2026-11-25","age":2,"bullish":99,"bearish":1,"risk":20,"strength":86,"price":16.28,"change_pct":0.12,"rvol":4.1,"score":92.5,
  "detail":{"state":{"state":"CHASE RISK","supporting":[],"contradicting":[],"risks":["price stretched far above its 20-day average (chase risk)"]}}},
 {"symbol":"SYND","state":"FAILED SETUP","since":"2026-11-26","age":1,"bullish":4,"bearish":60,"risk":0,"strength":45,"price":19.4,"change_pct":-0.058,"rvol":2.2,"score":56.7,
  "detail":{"state":{"state":"FAILED SETUP","supporting":[],"contradicting":["below the 20-day average"],"risks":[]}}},
 {"symbol":"SYNE","state":"EARLY WATCH","since":"2026-11-26","age":1,"bullish":20,"bearish":2,"risk":0,"strength":46,"price":19.95,"change_pct":0.02,"rvol":1.6,"score":36.3,
  "detail":{"state":{"state":"EARLY WATCH","supporting":["quiet accumulation proxy: small move, rising volume, positive CMF"],"contradicting":[],"risks":[]}}},
 {"symbol":"SYNF","state":"AVOID","since":"2026-11-26","age":1,"bullish":31,"bearish":22,"risk":58,"strength":100,"price":1.01,"change_pct":0.08,"rvol":18.4,"score":59.7,
  "detail":{"state":{"state":"AVOID","supporting":[],"contradicting":[],"risks":["low liquidity (avg USD 0.1M/day)","low price (USD 1.01)"]}}}
 ],"note":"EXPERIMENTAL"}"""

private const val ALERTS = """[
 {"id":3,"created_at":"2026-11-27T15:40:00Z","symbol":"SYNA","kind":"setup","score":70.4,"details":{"state":"BULLISH SETUP","detect_latency_s":1500}},
 {"id":2,"created_at":"2026-11-27T15:20:00Z","symbol":"SYNC","kind":"intraday_volume","score":9.1,"details":{"rvol_slot":9.1,"spike":3.0,"detect_latency_s":1560}},
 {"id":1,"created_at":"2026-11-26T22:40:00Z","symbol":"SYNF","kind":"daily_candidate","score":18.4,"quality":"low_price","details":{}}
]"""

// Synthetic Trade Ideas (shadow mode) and portfolio for layout renders only.
private const val IDEAS = """{"session_date":"2026-11-26","horizon":"5",
 "buy":[{"rank":1,"symbol":"SYNA","name":"Synthetic A Corporation Common Stock","decision":"BUY","state":"SETUP FORMING","price":32.4,
   "change_pct":0.021,"bullish":68,"bearish":18,"risk":12,"risk_level":"LOW","relative_trade_count":2.4,"signal_age_sessions":1,
   "data_through":"2026-11-26T21:00:00Z","official":false,"stage":"early",
   "one_line":"Possible entry: setup forming; executed trades 2.4x the 20-session norm"},
  {"rank":2,"symbol":"SYNB","name":"Synthetic B Holdings Inc","decision":"BUY","state":"BULLISH SETUP","price":118.25,"change_pct":-0.004,
   "bullish":61,"bearish":30,"risk":34,"risk_level":"MEDIUM","relative_trade_count":1.6,"signal_age_sessions":3,"official":false,
   "one_line":"Possible entry: bullish setup"}],
 "sell":[{"rank":1,"symbol":"SYNC","decision":"SELL","action":"SELL ALL","priority":3,"state":"FAILED SETUP","price":16.3,
   "change_pct":-0.061,"bearish":72,"risk":44,"risk_level":"HIGH","owned":true,"shares":12.3456,"unrealised_pct":-0.083,"official":false,
   "one_line":"Risk to the position: failed setup"}],
 "hold":[],"watch":[{"rank":1,"symbol":"SYNW","decision":"WATCH","research_state":"CHASE RISK","price":12.5,"change_pct":0.09,
   "bullish":52,"risk":30,"risk_level":"MEDIUM","manual_watch":true,"official":false,"one_line":"Watching: stretched, wait for consolidation"}],
 "counts":{"buy":2,"sell":1,"hold":0,"watch":1},"shadow_counts":{"buy":2,"sell":1,"hold":0,"watch":1},"official_counts":{"buy":0,"sell":0,"hold":0},
 "sort_options":{"buy":[{"key":"risk_adjusted","label":"Risk-adjusted expected return","enabled":false,"reason":"needs a CONSISTENT OUT-OF-SAMPLE verdict"},
   {"key":"strength","label":"Signal strength","enabled":true}]},"sort_applied":{"buy":"strength","sell":"lowest_risk","hold":"strength"},
 "validation":{"status":{"buy":{"verdict":"INSUFFICIENT EVIDENCE","validated":false}}},
 "costs":{"round_trip_pct":0.0296},"portfolio":{"held":1,"stale":false}}"""

private const val PORTFOLIO = """{"positions":[{"symbol":"SYNC","shares":12.3456,"avg_cost":17.78,"cost_basis":219.5,"last_price":16.3,
  "market_value":201.23,"unrealised":-18.27,"unrealised_pct":-0.083,"realised":4.1,"fees":5.99,"held":true,"transactions":3}],
 "held_symbols":["SYNC"],"totals":{"market_value":201.23,"cost":219.5,"unrealised":-18.27,"realised":4.1,"fees":5.99,"fx_fees_nzd":1.6},
 "confirmed_at":"2026-11-25T08:00:00Z","age_days":2,"stale":false,"note":"Average-cost method (synthetic sample)."}"""
