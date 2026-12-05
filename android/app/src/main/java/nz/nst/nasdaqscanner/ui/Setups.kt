@file:OptIn(ExperimentalLayoutApi::class, ExperimentalMaterial3Api::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.PositionSizer
import nz.nst.nasdaqscanner.core.SetupRow
import nz.nst.nasdaqscanner.core.States
import nz.nst.nasdaqscanner.core.SymbolSetupLatest

@Composable
fun stateColor(state: String?): Color {
    val mc = LocalMarketColors.current
    return when (States.info(state)?.tone) {
        States.Tone.POSITIVE -> mc.up
        States.Tone.NEGATIVE -> mc.down
        States.Tone.CAUTION -> mc.warn
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
}

@Composable
fun StateBadge(state: String?) {
    if (state == null) return
    val c = stateColor(state)
    Surface(shape = RoundedCornerShape(6.dp), color = c.copy(alpha = 0.16f)) {
        Text(States.info(state)?.label ?: state, color = c, style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp))   // wraps, never cut
    }
}

/** Three compact 0–100 bars: bullish, bearish, risk (experimental heuristics, not probabilities). */
@Composable
fun ScoreBars(bullish: Double?, bearish: Double?, risk: Double?) {
    val mc = LocalMarketColors.current
    Column(Modifier.fillMaxWidth()) {
        ScoreBar("Bullish", bullish, mc.up)
        ScoreBar("Bearish", bearish, mc.down)
        ScoreBar("Risk", risk, mc.warn)
    }
}

@Composable
private fun ScoreBar(label: String, v: Double?, color: Color) {
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.labelSmall, modifier = Modifier.width(56.dp), maxLines = 1)
        Box(Modifier.weight(1f).height(6.dp).clip(RoundedCornerShape(3.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant)) {
            if (v != null) Box(Modifier.fillMaxWidth((v / 100).toFloat().coerceIn(0f, 1f)).height(6.dp).background(color))
        }
        Text(v?.let { Fmt.num(it, 0) } ?: Fmt.NA, style = MaterialTheme.typography.labelSmall,
            modifier = Modifier.width(32.dp).padding(start = 6.dp), maxLines = 1)
    }
}

/** Compact list row for a research state (scanner modes, dashboard sections). */
@Composable
fun SetupRowItem(r: SetupRow, vm: AppViewModel) {
    Row(Modifier.fillMaxWidth().clickable { vm.openDetail(r.symbol) }.padding(horizontal = 12.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.Center) {
                Text(r.symbol, fontWeight = FontWeight.Bold, maxLines = 1)
                StateBadge(r.state)
            }
            val why = r.detail?.state?.supporting?.firstOrNull() ?: r.detail?.state?.risks?.firstOrNull()
            if (why != null) Text(why, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(Fmt.num(r.price), maxLines = 1)
            Text(arrowPct(r.changePct), color = changeColor(r.changePct), style = MaterialTheme.typography.labelSmall, maxLines = 1)
        }
        Spacer(Modifier.width(10.dp))
        Column(horizontalAlignment = Alignment.End, modifier = Modifier.width(52.dp)) {
            Text("B ${r.bullish?.let { Fmt.num(it, 0) } ?: Fmt.NA}", style = MaterialTheme.typography.labelSmall, maxLines = 1)
            Text("R ${r.risk?.let { Fmt.num(it, 0) } ?: Fmt.NA}", style = MaterialTheme.typography.labelSmall, maxLines = 1,
                color = if ((r.risk ?: 0.0) >= 40) LocalMarketColors.current.warn else MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** Scanner mode backed by research states. */
@Composable
fun SetupModeList(vm: AppViewModel, mode: ScannerMode) {
    val st by vm.setups.collectAsState()
    val all = st.data?.rows.orEmpty()
    val rows = if (mode == ScannerMode.OPPORTUNITIES) States.topOpportunities(all, 50)
               else States.inGroup(all, mode.states ?: emptySet())
    PullToRefreshBox(isRefreshing = vm.manualRefreshing.collectAsState().value, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.setupList) {
            item {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 4.dp)) {
                    Text("Session ${st.data?.sessionDate ?: Fmt.NA} ET · ${rows.size} stocks", style = MaterialTheme.typography.labelMedium)
                    Text(when (mode) {
                        ScannerMode.OPPORTUNITIES -> "Bullish or forming setups with a risk score below 40, by bullish score."
                        ScannerMode.EARLY -> "Early signs and setups that are still forming: watch, not confirmed."
                        ScannerMode.BULLISH -> "Confirmed bullish setups and trend continuation."
                        ScannerMode.BEARISH -> "Bearish setups, failed setups and exit watch."
                        else -> "Chase risk and avoid: stretched, illiquid, low-priced or high-risk."
                    } + " EXPERIMENTAL research states, not validated; not buy/sell instructions.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item { StateBox(rows.isNotEmpty(), st.loading, st.error, st.offline,
                if (st.data?.sessionDate == null) "No research states yet (server ≥ 0.12.0 computes them in the daily scan)." else "No stocks in this group today.") { vm.refreshNow() } }
            items(rows, key = { it.symbol }) { r -> SetupRowItem(r, vm); HorizontalDivider() }
        }
    }
}

/** Stock detail: the research state explained in plain language (Simple mode shows this first). */
@Composable
fun SetupCard(latest: SymbolSetupLatest?, lastPrice: Double?) {
    SectionCard("Setup (experimental)") {
        val s = latest?.detail?.state
        if (latest == null || s == null) {
            Text("No research state for this stock yet. It is computed for eligible stocks in the daily scan (server ≥ 0.12.0).",
                style = MaterialTheme.typography.bodySmall)
            return@SectionCard
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            StateBadge(latest.state ?: "—")
            Spacer(Modifier.width(8.dp))
            Text(listOfNotNull(latest.since?.let { "since $it" }, latest.age?.let { "$it session(s)" }).joinToString(" · "),
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        States.info(latest.state)?.let { Text(it.meaning, style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 4.dp)) }
        s.chaseRisk?.let { c ->
            val riskColor = when (c.riskLevel) {
                "HIGH" -> LocalMarketColors.current.down
                "MEDIUM" -> LocalMarketColors.current.warn
                else -> MaterialTheme.colorScheme.onSurfaceVariant
            }
            Text("Chase-risk breakdown", style = MaterialTheme.typography.titleSmall,
                modifier = Modifier.padding(top = 8.dp))
            Text("Risk: \${c.riskLevel ?: "—"}", color = riskColor, fontWeight = FontWeight.Bold,
                style = MaterialTheme.typography.labelMedium)
            MetricLine("Current price", c.price?.let { "$" + Fmt.num(it) } ?: Fmt.NA)
            MetricLine("20-day average (SMA20)", c.sma20?.let { "$" + Fmt.num(it) } ?: Fmt.NA)
            MetricLine("Above SMA20", Fmt.pct(c.distancePct).removePrefix("+"), riskColor)
            MetricLine("Extension", c.extensionAtr?.let { Fmt.num(it, 1) + " ATR" } ?: Fmt.NA)
            Text(c.guidance ?: "Wait for consolidation or a pullback toward SMA20; avoid chasing.",
                style = MaterialTheme.typography.bodySmall, color = riskColor,
                modifier = Modifier.padding(top = 4.dp))
            Text("Reference bands: below 5% = low; 5–8% = medium; 8% or more = high. ATR extension can raise the risk band.",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.height(6.dp))
        ScoreBars(latest.bullish, latest.bearish, latest.risk)
        Bullets("Why this stock?", s.supporting, MaterialTheme.colorScheme.onSurface)
        Bullets("Against", s.contradicting, MaterialTheme.colorScheme.onSurfaceVariant)
        Bullets("Risks", s.risks, LocalMarketColors.current.warn)
        if (s.invalidation != null) {
            Text("Invalidation", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
            Text(s.invalidation + (s.invalidationLevel?.let { " (level ${Fmt.num(it)})" } ?: ""), style = MaterialTheme.typography.bodySmall)
        }
        Text("Not available to this system: " + s.unavailableData.joinToString(", "),
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
        Text("Historical performance: ${s.validation ?: "NOT VALIDATED"}. A research label, not a buy/sell instruction; " +
                "scores are not probabilities.", style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
        PositionCalculator(lastPrice, s.invalidationLevel)
    }
}

@Composable
private fun Bullets(title: String, items: List<String>, color: Color) {
    if (items.isEmpty()) return
    Text(title, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
    items.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall, color = color) }
}

/** Local calculator: nothing is pre-filled for capital or risk (no default personal risk level). */
@Composable
fun PositionCalculator(lastPrice: Double?, invalidation: Double?) {
    var open by remember { mutableStateOf(false) }
    TextButton(onClick = { open = !open }) { Text(if (open) "Hide position-size calculator" else "Position-size calculator") }
    if (!open) return
    var capital by remember { mutableStateOf("") }
    var riskPct by remember { mutableStateOf("") }
    var entry by remember { mutableStateOf(lastPrice?.let { Fmt.num(it).replace(",", "") } ?: "") }
    var stop by remember { mutableStateOf(invalidation?.let { Fmt.num(it).replace(",", "") } ?: "") }
    var target by remember { mutableStateOf("") }
    @Composable
    fun field(label: String, v: String, set: (String) -> Unit) = OutlinedTextField(
        value = v, onValueChange = { set(it.filter { c -> c.isDigit() || c == '.' }.take(14)) }, singleLine = true,
        label = { Text(label, maxLines = 1) }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp))
    field("Your capital (USD)", capital) { capital = it }
    field("Risk you choose (% of capital)", riskPct) { riskPct = it }
    field("Entry price", entry) { entry = it }
    field("Stop / invalidation price", stop) { stop = it }
    field("Target (optional, hypothetical)", target) { target = it }
    val r = PositionSizer.size(capital.toDoubleOrNull(), riskPct.toDoubleOrNull(), entry.toDoubleOrNull(), stop.toDoubleOrNull())
    if (r == null) Text("Enter all fields; the stop must be below the entry.", style = MaterialTheme.typography.labelSmall)
    else {
        MetricLine("Shares", r.shares.toString())
        MetricLine("Risk per share", Fmt.num(r.riskPerShare))
        MetricLine("Maximum loss at the stop", "$" + Fmt.num(r.maxLoss))
        MetricLine("Position value", "$" + Fmt.num(r.positionValue) + " (" + Fmt.num(r.positionPctOfCapital, 1) + "% of capital)")
        PositionSizer.rewardRisk(entry.toDoubleOrNull(), stop.toDoubleOrNull(), target.toDoubleOrNull())?.let {
            MetricLine("Hypothetical reward : risk", Fmt.num(it, 2) + " : 1")
        }
        Text(r.gapNote, style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
    }
}

/** Dashboard section of research states (compact; tap a row for details). */
@Composable
fun SetupSection(title: String, rows: List<SetupRow>, vm: AppViewModel, mode: ScannerMode, max: Int = 4) {
    if (rows.isEmpty()) return
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(vertical = 6.dp)) {
            Row(Modifier.padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("$title (${rows.size})", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f), maxLines = 1)
                TextButton(onClick = { vm.setScannerMode(mode); vm.selectTab(Tab.SCANNER) }) { Text("All", maxLines = 1) }
            }
            rows.take(max).forEach { SetupRowItem(it, vm) }
        }
    }
}

@Composable
fun StateCountChips(counts: Map<String, Int>) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        States.ALL.keys.filter { (counts[it] ?: 0) > 0 }.forEach { s ->
            Row(verticalAlignment = Alignment.CenterVertically) { StateBadge(s); Text(" ${counts[s]}", style = MaterialTheme.typography.labelSmall) }
        }
    }
}

/** Tiny line of recent daily closes (green if up over the period, red if down). Nothing drawn without data. */
@Composable
fun Sparkline(closes: List<Double>?) {
    if (closes == null || closes.size < 2) { Spacer(Modifier.width(56.dp)); return }
    val mc = LocalMarketColors.current
    val color = if (closes.last() >= closes.first()) mc.up else mc.down
    androidx.compose.foundation.Canvas(Modifier.width(56.dp).height(22.dp)) {
        val lo = closes.min(); val hi = closes.max(); val rng = (hi - lo).takeIf { it > 0 } ?: 1.0
        val step = size.width / (closes.size - 1)
        var prev: androidx.compose.ui.geometry.Offset? = null
        closes.forEachIndexed { i, c ->
            val p = androidx.compose.ui.geometry.Offset(i * step, (size.height - ((c - lo) / rng * size.height)).toFloat())
            prev?.let { drawLine(color, it, p, strokeWidth = 2f) }
            prev = p
        }
    }
}
