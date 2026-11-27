package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.States
import nz.nst.nasdaqscanner.core.Signals

@Composable
fun DetailScreen(vm: AppViewModel) {
    val d by vm.detail.collectAsState()
    val wl by vm.watchlist.collectAsState()
    val st = d ?: return
    val watched = wl.data?.any { it.symbol == st.symbol } == true
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 12.dp)) {
        val meta = st.bars.data?.meta
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
            Column(Modifier.weight(1f)) {
                Text(st.symbol, style = MaterialTheme.typography.headlineSmall)
                Text(meta?.name ?: "", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            OutlinedButton(onClick = { if (watched) vm.removeWatch(st.symbol) else vm.addWatch(st.symbol) }) {
                Text(if (watched) "★ Watching" else "☆ Watch")
            }
        }
        if (meta?.active == 0) Text("Archived / delisted symbol", color = MaterialTheme.colorScheme.error)
        st.row?.let { r ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                FlashText("D|${r.symbol}|price", Fmt.num(r.price), style = MaterialTheme.typography.titleLarge)
                Spacer(Modifier.width(8.dp))
                FlashText("D|${r.symbol}|change", arrowPct(r.changePct), color = changeColor(r.changePct), style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.weight(1f))
                ScoreBadge(r.score, "D|${r.symbol}|score")
            }
            BadgeRow(signalBadges(r))
        }
        // Simple mode (default): the research state explained first. Advanced: every indicator below the chart.
        val advanced by vm.detailAdvanced.collectAsState()
        Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            FilterChip(!advanced, { vm.setDetailAdvanced(false) }, { Text("Simple", maxLines = 1) })
            Spacer(Modifier.width(6.dp))
            FilterChip(advanced, { vm.setDetailAdvanced(true) }, { Text("Advanced", maxLines = 1) })
        }
        IdeaSection(st.idea, if (st.timeframe == "1Day") st.bars.data?.bars.orEmpty() else emptyList())
        SetupCard(st.setup?.latest, st.row?.price ?: st.bars.data?.bars?.lastOrNull()?.close)
        Row(Modifier.padding(vertical = 6.dp)) {
            FilterChip(st.timeframe == "1Day", { vm.setDetailTimeframe("1Day") }, { Text("Daily") })
            Spacer(Modifier.width(6.dp))
            FilterChip(st.timeframe == "5Min", { vm.setDetailTimeframe("5Min") }, { Text("5-min") })
        }
        if (StateBox(!st.bars.data?.bars.isNullOrEmpty(), st.bars.loading, st.bars.error, st.bars.offline,
                "No ${if (st.timeframe == "1Day") "daily" else "5-min"} bars for this symbol.") { vm.setDetailTimeframe(st.timeframe) }) {
            val bars = st.bars.data!!.bars
            CandleChart(bars, intraday = st.timeframe != "1Day")
            val last = bars.last()
            Text("Last bar ${if (st.timeframe == "1Day") last.sessionDate ?: "" else Fmt.bothZones(last.ts, NZ)} · " +
                    "O ${Fmt.num(last.open)} H ${Fmt.num(last.high)} L ${Fmt.num(last.low)} C ${Fmt.num(last.close)} · " +
                    "Vol ${Fmt.compact(last.volume.toDouble())} · ${last.feed.uppercase()} delayed",
                style = MaterialTheme.typography.labelSmall)
        }
        val r = st.row
        if (!advanced) {
            st.setup?.history?.takeIf { it.size > 1 }?.let { h ->
                SectionTitle("State history (latest first)")
                h.take(10).forEach { x -> Text("${x.sessionDate} · ${States.info(x.state)?.label ?: "no state"}",
                    style = MaterialTheme.typography.bodySmall) }
            }
            Text("Switch to Advanced for every indicator and the composite-score breakdown.",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(vertical = 8.dp))
        } else if (r == null) {
            Text("Scanner metrics appear here when this stock is in the latest daily ranking or intraday top 10.",
                style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 8.dp))
        } else {
            val m = r.metrics
            SectionTitle("Scanner metrics")
            MetricLine("Relative volume (RVOL, 20 sessions)", Fmt.ratio(r.rvol))
            MetricLine("Volume / avg20", "${Fmt.compact(r.volume?.toDouble())} / ${Fmt.compact(r.avg20Volume)}")
            MetricLine("Buy/sell pressure (est.)", Fmt.num(m.closeLocation), changeColor(m.closeLocation),
                hint = "Estimate from where the close sits in the bar's range (−1 low … +1 high). Not trade-side volume.")
            MetricLine("CMF 20", Fmt.num(m.cmf20)); MetricLine("MFI 14", Fmt.num(m.mfi14, 1))
            if (m.rvolSlot != null || m.vwap != null) {
                SectionTitle("Intraday (5-min)")
                MetricLine("Slot RVOL (time of day)", Fmt.ratio(m.rvolSlot))
                MetricLine("Volume spike", Fmt.ratio(m.spike))
                MetricLine("Momentum 15 min", arrowPct(m.momentum15m), changeColor(m.momentum15m))
                MetricLine("VWAP / price vs VWAP", "${Fmt.num(m.vwap)} / ${arrowPct(m.priceVsVwap)}")
                MetricLine("A/D (session)", Fmt.compact(m.adSession))
            }
            m.signals?.let { SignalsSection(it) }
            m.score?.let { sc ->
                SectionTitle("Composite score ${Fmt.num(sc.score, 1)} / 100 (${sc.direction ?: Fmt.NA})")
                Text("Points per component (— = data unavailable). Coverage ${Fmt.pct(sc.coverage, 0).removePrefix("+")}. " +
                        "A ranking, not a probability of success.",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                sc.components.forEach { (k, v) -> MetricLine(k.replace('_', ' '), Fmt.num(v, 1)) }
            }
        }
        if (st.alerts.isNotEmpty()) {
            SectionTitle("Signal history (alerts)")
            st.alerts.forEach { a -> Text("${Fmt.bothZones(a.createdAt, NZ)} · ${a.kind.replace('_', ' ')} · score ${Fmt.num(a.score)}",
                style = MaterialTheme.typography.bodySmall) }
        }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
fun SignalsSection(s: Signals) {
    SectionTitle("Signals (daily)")
    MetricLine("Gap", arrowPct(s.gapPct), changeColor(s.gapPct))
    MetricLine("Unusual volume (z-score)", Fmt.num(s.volumeZ))
    MetricLine("Volume acceleration (3d / 20d)", Fmt.ratio(s.volumeAcceleration))
    MetricLine("Price acceleration (ROC5 change)", arrowPct(s.priceAcceleration), changeColor(s.priceAcceleration))
    MetricLine("Momentum ROC 5 sessions", arrowPct(s.roc5), changeColor(s.roc5))
    MetricLine("Trend vs SMA20", arrowPct(s.trendVsSma20), changeColor(s.trendVsSma20))
    MetricLine("Extension vs SMA20 (ATR units)", s.extensionAtr?.let { Fmt.num(it, 1) + " ATR" } ?: Fmt.NA,
        if (s.overextendedUp == true || s.overextendedDown == true) LocalMarketColors.current.warn else androidx.compose.ui.graphics.Color.Unspecified,
        hint = if (s.overextendedUp == true) "Stretched: price is far above its 20-day average. Chase risk; not a buy signal."
               else if (s.overextendedDown == true) "Stretched far below the 20-day average." else null)
    MetricLine("Breakout (20-session high / low)", when { s.breakoutUp == true -> "▲ up"; s.breakoutDown == true -> "▼ down"
        s.breakoutUp == null -> Fmt.NA; else -> "no" })
    MetricLine("Consolidation before today (range/ATR)", "${Fmt.num(s.consolidationRangeAtr)} ${if (s.consolidating == true) "(tight)" else ""}")
    MetricLine("Volatility ATR14", Fmt.pct(s.atr14Pct).removePrefix("+"))
    MetricLine("Liquidity (avg20 $ volume)", Fmt.compact(s.avg20DollarVolume))
}
