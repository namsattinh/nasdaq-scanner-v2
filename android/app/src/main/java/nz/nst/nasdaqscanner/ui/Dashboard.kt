package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.ResultRow
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val CLOCK = DateTimeFormatter.ofPattern("EEE dd MMM HH:mm:ss", Locale.US)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(vm: AppViewModel) {
    val market by vm.market.collectAsState()
    val ranking by vm.ranking.collectAsState()
    val intraday by vm.intraday.collectAsState()
    val alerts by vm.alerts.collectAsState()
    val watch by vm.watchlist.collectAsState()
    val eval by vm.evaluation.collectAsState()
    val conn by vm.connection.collectAsState()
    val lastOk by vm.lastSuccess.collectAsState()
    var now by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(Unit) { while (true) { now = Instant.now(); delay(1000) } }
    val rows = ranking.data?.rows.orEmpty()
    val loading = ranking.loading || market.loading
    PullToRefreshBox(isRefreshing = loading && ranking.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.dashboardList) {
            item {
                val m = market.data
                SectionCard("Market") {
                    val state = when (m?.market?.state) {
                        "open" -> "OPEN"; "pre_open" -> "PRE-OPEN (session today)"
                        else -> when (m?.market?.dayType) { "holiday" -> "CLOSED — US holiday"; "weekend" -> "CLOSED — weekend"; null -> "…"; else -> "CLOSED" }
                    }
                    Text(state, style = MaterialTheme.typography.titleLarge, color = if (m?.market?.state == "open") LocalMarketColors.current.up else MaterialTheme.colorScheme.onSurface)
                    if (m?.market?.earlyClose == true) Text("Early close today (13:00 ET)", color = LocalMarketColors.current.warn)
                    Spacer(Modifier.height(4.dp))
                    MetricLine("New Zealand", CLOCK.format(now.atZone(NZ)))
                    MetricLine("US Eastern (market)", CLOCK.format(now.atZone(ZoneId.of("America/New_York"))))
                    m?.market?.let { mk ->
                        if (mk.openUtc != null) MetricLine("Session", "${Fmt.bothZones(mk.openUtc, NZ)} → ${Fmt.bothZones(mk.closeUtc, NZ).substringBefore(" ·")}")
                        MetricLine("Next open", Fmt.bothZones(mk.nextOpenUtc, NZ))
                    }
                }
            }
            item {
                val m = market.data
                SectionCard("Data & connection") {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        ConnectionDot(conn); Spacer(Modifier.width(6.dp)); Text(connectionLabel(conn), fontWeight = FontWeight.SemiBold)
                    }
                    Text("${(m?.data?.feed ?: "sip").uppercase()} Delayed — NOT Realtime (≥${m?.data?.feedDelayMinutes ?: 20} min)",
                        color = LocalMarketColors.current.warn, style = MaterialTheme.typography.labelMedium)
                    MetricLine("Market data through (daily)", Fmt.bothZones(m?.data?.latestDailyDataThrough, NZ))
                    MetricLine("Market data through (5-min)", Fmt.bothZones(m?.data?.latestIntradayDataThrough, NZ))
                    MetricLine("Scanner computed (daily)", Fmt.bothZones(ranking.data?.run?.finishedAt, NZ))
                    MetricLine("App fetched", ranking.updatedAt?.let { Fmt.bothZones(it.toString(), NZ) } ?: Fmt.NA)
                    MetricLine("Last successful refresh", agoText(lastOk))
                    MetricLine("Backend version", m?.version ?: Fmt.NA)
                }
            }
            item {
                val st = ranking.data?.run?.stats
                SectionCard("Today's scan (session ${ranking.data?.run?.sessionDate ?: Fmt.NA} ET)") {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Stat("Scanned", st?.get("symbols_with_bar")?.toString() ?: Fmt.NA)
                        Stat("Eligible", st?.get("eligible")?.toString() ?: Fmt.NA)
                        Stat("Candidates", st?.get("candidates")?.toString() ?: Fmt.NA)
                        Stat("Intraday top", intraday.data?.tracked?.size?.toString() ?: Fmt.NA)
                    }
                    TextButton(onClick = { vm.selectTab(Tab.SCANNER) }) { Text("Open scanner →") }
                }
            }
            if (ranking.data == null) item { StateBox(false, ranking.loading, ranking.error, ranking.offline, "No daily scan yet.") { vm.refreshNow() } }
            fun leaders(title: String, sel: (ResultRow) -> Double?, fmt: (Double?) -> String) = item {
                val top = rows.filter { sel(it) != null }.sortedByDescending { sel(it) }.take(5)
                if (top.isNotEmpty()) SectionCard(title) { top.forEach { r -> LeaderRow(r, fmt(sel(r)), vm) } }
            }
            leaders("Composite score leaders", { it.score }) { Fmt.num(it, 0) }
            leaders("RVOL leaders", { it.rvol }) { Fmt.ratio(it) }
            leaders("Unusual volume (z-score)", { it.metrics.signals?.volumeZ }) { Fmt.num(it, 1) + "σ" }
            leaders("Momentum leaders (day change)", { it.changePct }) { arrowPct(it) }
            item {
                val bo = rows.filter { it.metrics.signals?.breakoutUp == true || it.metrics.signals?.breakoutDown == true }.take(6)
                if (bo.isNotEmpty()) SectionCard("Breakout candidates") {
                    bo.forEach { r -> LeaderRow(r, if (r.metrics.signals?.breakoutUp == true) "▲ breakout" else "▼ breakdown", vm) }
                }
            }
            item {
                val ir = intraday.data?.rows.orEmpty()
                SectionCard("Intraday top 10") {
                    if (ir.isEmpty()) Text("No intraday bars yet — they appear during the US session plus the data delay.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    ir.take(10).forEach { r -> LeaderRow(r, "slot RVOL ${Fmt.ratio(r.metrics.rvolSlot)}", vm, intradayRow = true) }
                }
            }
            item {
                val active = alerts.data.orEmpty().filter { !it.suppressed }
                SectionCard("Alerts", action = { TextButton(onClick = { vm.selectTab(Tab.ALERTS) }) { Text("All →") } }) {
                    Text("${active.size} active (latest 200)", fontWeight = FontWeight.SemiBold)
                    active.take(3).forEach { a ->
                        Text("${a.symbol} · ${a.kind.replace('_', ' ')} · ${Fmt.bothZones(a.createdAt, NZ)}",
                            style = MaterialTheme.typography.bodySmall, modifier = Modifier.clickable { vm.openDetail(a.symbol) }.padding(vertical = 2.dp))
                    }
                }
            }
            item {
                val w = watch.data.orEmpty()
                SectionCard("Watchlist", action = { TextButton(onClick = { vm.selectTab(Tab.WATCHLIST) }) { Text("Open →") } }) {
                    if (w.isEmpty()) Text("Empty. Add stocks from the scanner or search.", style = MaterialTheme.typography.bodySmall)
                    w.take(5).forEach { item ->
                        Row(Modifier.fillMaxWidth().clickable { vm.openDetail(item.symbol) }.padding(vertical = 3.dp)) {
                            Text(item.symbol, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                            Text(Fmt.num(item.lastClose))
                        }
                    }
                }
            }
            item {
                val rep = eval.data?.report
                SectionCard("Backtesting summary", action = { TextButton(onClick = { vm.open(Route.Analytics) }) { Text("Details →") } }) {
                    val c5 = rep?.candidates?.get("all")?.get("5")
                    val b5 = rep?.baselineEligible?.get("5")
                    if (rep == null || rep.error != null) Text(eval.data?.note ?: rep?.error ?: "Not calculated yet (weekly).", style = MaterialTheme.typography.bodySmall)
                    else {
                        MetricLine("Candidates, 5-session mean", arrowPct(c5?.mean), changeColor(c5?.mean))
                        MetricLine("Candidates, hit rate (n=${c5?.n ?: 0})", c5?.hitRate?.let { Fmt.pct(it, 0).removePrefix("+") } ?: Fmt.NA)
                        MetricLine("Baseline (all eligible), 5-session mean", arrowPct(b5?.mean), changeColor(b5?.mean))
                        Text("Past results only, before costs. Updated ${Fmt.bothZones(rep.generatedAt, NZ)}.",
                            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}

@Composable
private fun Stat(label: String, value: String) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        Text(value, style = MaterialTheme.typography.titleLarge)
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun LeaderRow(r: ResultRow, value: String, vm: AppViewModel, intradayRow: Boolean = false) {
    val p = if (intradayRow) "I" else "D"
    Row(Modifier.fillMaxWidth().clickable { vm.openDetail(r.symbol, r) }.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(r.symbol, fontWeight = FontWeight.Bold, modifier = Modifier.width(64.dp))
        FlashText("$p|${r.symbol}|price", Fmt.num(r.price), modifier = Modifier.width(76.dp))
        val chg = if (intradayRow) r.metrics.momentum15m else r.changePct
        FlashText("$p|${r.symbol}|change", arrowPct(chg), color = changeColor(chg), modifier = Modifier.weight(1f))
        Text(value, fontWeight = FontWeight.SemiBold)
    }
}
