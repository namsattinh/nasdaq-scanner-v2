package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import nz.nst.nasdaqscanner.core.AlertRules
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.Severity
import nz.nst.nasdaqscanner.core.States
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

private val HM = DateTimeFormatter.ofPattern("EEE HH:mm", Locale.US)

/**
 * Compact dashboard (R3): market + data freshness first, then the research-state sections, important alerts and the
 * watchlist. Infrastructure details live in About → System status. Every research state is EXPERIMENTAL.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(vm: AppViewModel) {
    val market by vm.market.collectAsState()
    val ranking by vm.ranking.collectAsState()
    val intraday by vm.intraday.collectAsState()
    val alerts by vm.alerts.collectAsState()
    val watch by vm.watchlist.collectAsState()
    val setups by vm.setups.collectAsState()
    val conn by vm.connection.collectAsState()
    val lastOk by vm.lastSuccess.collectAsState()
    var now by remember { mutableStateOf(Instant.now()) }
    LaunchedEffect(Unit) { while (true) { now = Instant.now(); delay(1000) } }
    val rows = setups.data?.rows.orEmpty()
    val loading = ranking.loading || market.loading || setups.loading
    PullToRefreshBox(isRefreshing = loading && market.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.dashboardList) {
            item { MarketCard(vm, now, lastOk) }
            item {
                Compact {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("Signals: EXPERIMENTAL · NOT VALIDATED", style = MaterialTheme.typography.labelMedium,
                            color = LocalMarketColors.current.warn, modifier = Modifier.weight(1f), maxLines = 2)
                        TextButton(onClick = { vm.open(Route.Backtest) }) { Text("Evidence", maxLines = 1) }
                    }
                    Text("States and scores are research aids from delayed data, not buy/sell instructions or probabilities.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    val counts = setups.data?.counts.orEmpty()
                    if (counts.isNotEmpty()) { Spacer(Modifier.height(4.dp)); StateCountChips(counts) }
                    if (setups.data?.sessionDate == null && !setups.loading)
                        Text("Research states appear after the next daily scan on server ≥ 0.12.0.", style = MaterialTheme.typography.labelSmall)
                }
            }
            item { SetupSection("Top opportunities", States.topOpportunities(rows), vm, ScannerMode.OPPORTUNITIES) }
            item { SetupSection("Early watch", States.inGroup(rows, States.EARLY), vm, ScannerMode.EARLY) }
            item { SetupSection("Bullish setups", States.inGroup(rows, States.BULLISH), vm, ScannerMode.BULLISH) }
            item { SetupSection("Bearish setups", States.inGroup(rows, States.BEARISH), vm, ScannerMode.BEARISH) }
            item { SetupSection("Chase risk", States.inGroup(rows, setOf("CHASE RISK")), vm, ScannerMode.RISK, max = 3) }
            item {
                val ir = intraday.data?.rows.orEmpty()
                if (ir.isNotEmpty()) Compact(title = "Intraday (top ${ir.size})", action = { TextButton(onClick = {
                    vm.setScannerMode(ScannerMode.INTRADAY); vm.selectTab(Tab.SCANNER) }) { Text("All", maxLines = 1) } }) {
                    ir.take(5).forEach { r ->
                        Row(Modifier.fillMaxWidth().clickable { vm.openDetail(r.symbol, r) }.padding(vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text(r.symbol, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f), maxLines = 1)
                            Text("slot RVOL ${Fmt.ratio(r.metrics.rvolSlot)}", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                        }
                    }
                }
            }
            item {
                val important = alerts.data.orEmpty().filter { !it.suppressed && AlertRules.severity(it) != Severity.INFO }
                Compact(title = "Recent important alerts", action = { TextButton(onClick = { vm.selectTab(Tab.ALERTS) }) { Text("All", maxLines = 1) } }) {
                    if (important.isEmpty()) Text("None. Daily-candidate notices are grouped in the Alerts tab.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    important.take(3).forEach { a ->
                        Row(Modifier.fillMaxWidth().clickable { vm.openDetail(a.symbol) }.padding(vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text(a.symbol, fontWeight = FontWeight.Bold, modifier = Modifier.width(64.dp), maxLines = 1)
                            Text(States.info(AlertRules.setupState(a))?.label ?: a.kind.replace('_', ' '),
                                style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text(Fmt.bothZones(a.createdAt, NZ).substringBefore(" ·"), style = MaterialTheme.typography.labelSmall, maxLines = 1)
                        }
                    }
                }
            }
            item {
                val w = watch.data.orEmpty()
                val byState = rows.associateBy { it.symbol }
                Compact(title = "Watchlist", action = { TextButton(onClick = { vm.selectTab(Tab.WATCHLIST) }) { Text("Open", maxLines = 1) } }) {
                    if (w.isEmpty()) Text("Empty. Add stocks from the scanner or search.", style = MaterialTheme.typography.labelSmall)
                    w.take(5).forEach { item ->
                        Row(Modifier.fillMaxWidth().clickable { vm.openDetail(item.symbol) }.padding(vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically) {
                            Text(item.symbol, fontWeight = FontWeight.Bold, modifier = Modifier.width(64.dp), maxLines = 1)
                            Row(Modifier.weight(1f)) { StateBadge(byState[item.symbol]?.state) }
                            Text(Fmt.num(item.lastClose), maxLines = 1)
                        }
                    }
                }
            }
            item {
                val st = ranking.data?.run?.stats
                Compact(title = "Today's scan (session ${ranking.data?.run?.sessionDate ?: Fmt.NA} ET)") {
                    Text("${st?.get("eligible") ?: Fmt.NA} eligible · ${st?.get("candidates") ?: Fmt.NA} candidates · " +
                            "${intraday.data?.tracked?.size ?: Fmt.NA} tracked intraday", style = MaterialTheme.typography.bodySmall)
                    if (ranking.data == null) StateBox(false, ranking.loading, ranking.error, ranking.offline, "No daily scan yet.") { vm.refreshNow() }
                }
            }
            item { Spacer(Modifier.height(16.dp)) }
        }
    }
}

/** Market state, sessions and the honest data delay, in one compact card. */
@Composable
private fun MarketCard(vm: AppViewModel, now: Instant, lastOk: Instant?) {
    val market by vm.market.collectAsState()
    val conn by vm.connection.collectAsState()
    val m = market.data
    val mk = m?.market
    val state = when (mk?.state) {
        "open" -> "Market OPEN"; "pre_open" -> "Pre-open (session today)"
        else -> when (mk?.dayType) { "holiday" -> "Closed: US holiday"; "weekend" -> "Closed: weekend"; null -> "…"; else -> "Market closed" }
    }
    Compact {
        Row(verticalAlignment = Alignment.CenterVertically) {
            ConnectionDot(conn); Spacer(Modifier.width(6.dp))
            Text(state, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f), maxLines = 1,
                color = if (mk?.state == "open") LocalMarketColors.current.up else MaterialTheme.colorScheme.onSurface)
            Text(HM.format(now.atZone(ZoneId.of("America/New_York"))) + " ET", style = MaterialTheme.typography.labelMedium, maxLines = 1)
        }
        if (mk?.earlyClose == true) Text("Early close today (13:00 ET)", color = LocalMarketColors.current.warn, style = MaterialTheme.typography.labelSmall)
        if (mk?.state != "open") Text("Next open: ${Fmt.bothZones(mk?.nextOpenUtc, NZ)}", style = MaterialTheme.typography.labelSmall)
        // Market-data time and the delay are shown separately from the app's refresh time (never conflated).
        val through = m?.data?.latestIntradayDataThrough ?: m?.data?.latestDailyDataThrough
        val delayMin = through?.let { runCatching { Duration.between(Instant.parse(it), now).toMinutes() }.getOrNull() }
        Text("Market data through ${Fmt.bothZones(through, NZ)}" +
                (if (mk?.state == "open" && delayMin != null) " (${delayMin} min behind)" else ""),
            style = MaterialTheme.typography.labelSmall)
        Text("SIP delayed ≥${m?.data?.feedDelayMinutes ?: 20} min, not realtime · app refreshed ${agoText(lastOk)}",
            style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
    }
}

/** Compact card with an optional title row (less padding than SectionCard; no fixed heights). */
@Composable
fun Compact(title: String? = null, action: (@Composable () -> Unit)? = null, content: @Composable () -> Unit) {
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
            if (title != null) Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f), maxLines = 2)
                action?.invoke()
            }
            content()
        }
    }
}
