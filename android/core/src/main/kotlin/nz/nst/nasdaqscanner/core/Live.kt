package nz.nst.nasdaqscanner.core

import kotlin.math.min

/**
 * Smart Value Flash: decides WHICH cells flash after a data refresh.
 * Cells are identified by (symbol, metric id), never by row position, so sorting, filtering or
 * scrolling can never cause a flash. Rules:
 *  - first load of a key: no flash (nothing to compare with);
 *  - unchanged value (within epsilon): no flash;
 *  - null <-> value: no flash (appearing/disappearing data is not an up/down move);
 *  - up -> UP, down -> DOWN (direction of change only, not "good" or "bad").
 */
class FlashTracker(private val epsilon: Double = 1e-9) {
    enum class Dir { UP, DOWN }

    private val last = HashMap<String, Double>()

    fun key(symbol: String, metric: String) = "$symbol|$metric"

    /** Feeds a fresh snapshot (key -> value); returns only the keys whose value moved. */
    fun update(snapshot: Map<String, Double?>): Map<String, Dir> {
        val out = HashMap<String, Dir>()
        for ((k, v) in snapshot) {
            val prev = last[k]
            if (v == null) { last.remove(k); continue }
            if (prev != null && kotlin.math.abs(v - prev) > epsilon * maxOf(1.0, kotlin.math.abs(prev))) {
                out[k] = if (v > prev) Dir.UP else Dir.DOWN
            }
            last[k] = v
        }
        return out
    }

    fun reset() = last.clear()

    companion object {
        /** Metrics that flash on the scanner rows. */
        val ROW_METRICS = listOf("price", "change", "volume", "rvol", "spike", "vol_accel", "pressure", "momentum", "score")

        fun rowSnapshot(rows: List<ResultRow>, intraday: Boolean): Map<String, Double?> = buildMap {
            for (r in rows) {
                val m = r.metrics
                put("${r.symbol}|price", r.price)
                put("${r.symbol}|change", if (intraday) m.momentum15m else r.changePct)
                put("${r.symbol}|volume", r.volume?.toDouble())
                put("${r.symbol}|rvol", if (intraday) m.rvolSlot else r.rvol)
                put("${r.symbol}|spike", m.spike ?: m.signals?.volumeZ)
                put("${r.symbol}|vol_accel", m.signals?.volumeAcceleration)
                put("${r.symbol}|pressure", m.closeLocation)
                put("${r.symbol}|momentum", m.momentum15m ?: m.signals?.roc5)
                put("${r.symbol}|score", r.score)
            }
        }
    }
}

/** Connection state shown in the app header and Settings. */
enum class Connection { CONNECTED, RECONNECTING, OFFLINE, UNAUTHORIZED, UNKNOWN }

/**
 * Auto-refresh timing: interval within backend-safe bounds, exponential backoff after failures,
 * and at most one request in flight per target (callers check [shouldStart]).
 */
class RefreshPolicy(intervalSeconds: Int = DEFAULT_SECONDS) {
    var intervalSeconds: Int = clamp(intervalSeconds)
        set(v) { field = clamp(v) }
    var consecutiveFailures: Int = 0
        private set
    private val inFlight = HashSet<String>()

    fun onSuccess() { consecutiveFailures = 0 }
    fun onFailure() { consecutiveFailures = min(consecutiveFailures + 1, 10) }

    /** Next delay: the interval, doubled per consecutive failure, capped at 5 minutes. */
    fun nextDelaySeconds(): Int {
        if (consecutiveFailures == 0) return intervalSeconds
        val backoff = intervalSeconds.toLong() shl min(consecutiveFailures, 6)
        return min(backoff, MAX_BACKOFF_SECONDS.toLong()).toInt().coerceAtLeast(intervalSeconds)
    }

    @Synchronized fun shouldStart(target: String): Boolean = inFlight.add(target)
    @Synchronized fun finished(target: String) { inFlight.remove(target) }

    companion object {
        const val DEFAULT_SECONDS = 30
        const val MIN_SECONDS = 15           // protects the 1 GB VM: no sub-15 s polling
        const val MAX_SECONDS = 900
        const val MAX_BACKOFF_SECONDS = 300
        val CHOICES = listOf(15, 30, 60, 120, 300)
        fun clamp(s: Int) = s.coerceIn(MIN_SECONDS, MAX_SECONDS)
    }
}

/** Release notes shipped with the app (shown in Settings → Release notes). */
object ReleaseNotes {
    data class Entry(val version: String, val date: String, val items: List<String>)

    val ALL = listOf(
        Entry("0.9.9", "2026-12-10", listOf(
            "Settings → Monitoring & alerts: Test notification and Test critical alert buttons, to hear the sound and feel the vibration")),
        Entry("0.9.8", "2026-12-09", listOf(
            "Layout: with large phone fonts, labels and values no longer squeeze into a column of single letters; values and buttons move to the next line instead")),
        Entry("0.9.7", "2026-12-08", listOf(
            "Settings → Web dashboard accounts: create web sign-in accounts, change any account's password (show/hide) and delete accounts, right from the phone")),
        Entry("0.9.6", "2026-12-06", listOf(
            "Chart: drag with one finger to read the date/time, open, high, low, close, change and volume of each bar; two fingers to zoom and pan")),
        Entry("0.9.5", "2026-12-06", listOf(
            "The app now finds and installs new versions by itself: Update now downloads the signed APK, checks it and opens Android's installer")),
        Entry("0.9.4", "2026-12-06", listOf(
            "When an update is available, a clear Download & install button downloads the new signed APK directly")),
        Entry("0.9.3", "2026-12-06", listOf(
            "Vietnamese: server reasons with numbers are now translated, and words are no longer broken by partial translation",
            "Idea and setup reasons are shown in full instead of being cut off with …")),
        Entry("0.9.2", "2026-12-06", listOf(
            "Chase-risk panel on the stock screen: price vs 20-day average, distance, ATR extension and a LOW/MEDIUM/HIGH caution band")),
        Entry("0.9.1", "2026-12-04", listOf(
            "Long-press to select and copy text; shorter Ideas tab title; more Vietnamese texts")),
        Entry("0.9.0", "2026-12-02", listOf(
            "Vietnamese language (default) with a Language switch in Settings → Appearance; notifications follow the chosen language")),
        Entry("0.8.0", "2026-11-29", listOf(
            "Simple Trade Ideas tab: BUY, SELL, HOLD, BUY WATCH and SELL WATCH, top 5 each, one line per stock: symbol, state, price and ×N",
            "×N = ESTIMATED buyer- (or seller-) initiated trades compared with the same time of day in earlier sessions (trade-by-trade classification with quotes)",
            "Stock screen: plain answers first (why, how much more buying/selling, what could go wrong, how fresh, proven or not); details under Advanced",
            "Auto refresh no longer flashes the whole screen: only changed values update",
            "Scrolling banner with developer, version and year (can be turned off)",
            "Check for updates works: shows Checking, Up to date or the new version",
            "Only NASDAQ stocks; sold-out positions are hidden",
        )),
        Entry("0.7.0", "2026-11-27", listOf(
            "New Trade Ideas tab: BUY (green), SELL (red), HOLD (blue) and WATCH (amber), with Top 3/5/10/20/50/Custom/All, horizon (intraday, 1–20 days) and sort; preferences are remembered",
            "Dynamic states: every stock has exactly one state; WATCH → BUY, BUY → WATCH, BUY → HOLD, HOLD → SELL, SELL → HOLD and closed positions update automatically after each scan, intraday run and portfolio change",
            "Anti-flicker: stricter entry than exit and two confirmations before a soft exit; SELL and invalidations are immediate",
            "Signal history timeline on the stock screen; transition notifications (choose the types in Settings)",
            "Sharesies import history with one-tap undo of an import",
            "Validated lists show only decisions proven out-of-sample; Experimental shows every rule-based idea, clearly labelled",
            "SELL (Sell all / Reduce / Take profit) and HOLD only for stocks you actually hold",
            "New Portfolio tab: Sharesies CSV import (checked before import) and manual transactions; average cost, realised/unrealised P/L, fees, FX fees; fractional shares",
            "Decision analysis on the stock screen: why, why now, early or late, evidence against, risks, invalidation, levels and scenarios, executed-trade activity with chart, estimated costs",
            "Executed trade count (not orders) is shown and used; order flow is reported as not available",
            "Colours: rises and positive P/L green, falls red; every colour also has a symbol or text",
            "Navigation: Home, Ideas, Scan, Portfolio (with Watchlist), Alerts; Settings from the top bar",
        )),
        Entry("0.6.0", "2026-11-27", listOf(
            "Redesigned dashboard: market and data delay first, then Top opportunities, Early watch, Bullish, Bearish and Chase-risk sections (experimental research states)",
            "Scanner modes: Opportunities, Early watch, Bullish, Bearish, Risk, Daily ranking, Intraday; scrollable tabs; filters wrap instead of breaking",
            "Stock detail: Simple mode with the setup card (why, against, risks, invalidation level) and Advanced mode with every indicator",
            "Position-size calculator: you enter capital and risk; nothing is assumed; gap risk is stated",
            "Watchlist: change, RVOL, state, score, risk, 30-day sparkline, sorting",
            "Alerts: 'Important only' by default with a daily summary of daily-candidate notices; research-state alerts",
            "About: system status, signal definitions, score methodology, backtest limitations",
            "Readable status bar in dark mode; bottom bar labels never cut",
        )),
        Entry("0.5.1", "2026-11-27", listOf(
            "Daily ranking: a missing score is shown as missing (never as 0) and explained when a scan predates the score",
            "Score sort matches the server: scored rows first, then unscored rows by RVOL",
            "Chart VWAP uses the same rule as the server (bar VWAP, else typical price)",
        )),
        Entry("0.5.0", "2026-11-27", listOf(
            "Overextension flag: distance from the 20-day average in ATR units; ≥3 ATR is marked as stretched (chase risk). Information only, the score is unchanged",
            "Intraday alerts now check every 5-minute bar (before: only the newest bar of each 15-minute run)",
            "Each intraday alert shows how many minutes after the bar it was detected",
        )),
        Entry("0.4.0", "2026-11-27", listOf(
            "Alert center: severity (Info / Warning / Critical), read/unread, filters, mark all read, unread badge",
            "Optional alert notifications: background check about every 15 min (Android JobScheduler, no paid push service)",
            "Notification settings: minimum severity, slot-RVOL threshold, watchlist only, cooldown, quiet hours (NZ), sound, vibration",
            "Tapping a notification opens the stock",
            "Update check from the server's release metadata (no GitHub token in the app)",
            "Advanced chart: pinch zoom, pan, crosshair with OHLC/volume, SMA20 and session VWAP (5-min)",
        )),
        Entry("0.3.0", "2026-11-26", listOf(
            "Backtesting screen: results of the weekly server-side backtest (holding 1/2/3/5/10/20 sessions)",
            "Win rate, average/median net return, 95% confidence interval, profit factor, MFE/MAE, benchmark",
            "Breakdowns by signal, score, price, RVOL, volume, liquidity, volatility, market regime and signal combinations",
            "Strategy equity curve vs benchmark, return distribution, composite-score walk-forward check",
            "Small samples (n < 30) are marked and must not be interpreted",
        )),
        Entry("0.2.0", "2026-11-26", listOf(
            "Professional design: dark mode by default, blue = up / red = down with ▲▼ arrows, aligned numbers",
            "New logo, adaptive icon and splash screen",
            "Dashboard: market status (open / closed / holiday), NZ and ET clocks, data freshness, leaders, alerts, watchlist, backtest summary",
            "Smart Value Flash: changed values flash blue (up) or red (down) for about 600 ms",
            "Auto Refresh every 30 s (adjustable), countdown, backoff after errors, pauses in the background",
            "Settings grouped: appearance, data & refresh, connection & security, application",
            "About page and release notes",
            "Saved filter presets and quick add to watchlist",
        )),
        Entry("0.1.0", "2026-11-26", listOf(
            "First release: secure login, daily ranking, intraday top 10, stock details with charts, search, watchlist, alerts, historical analysis",
        )),
    )
}
