@file:OptIn(ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.BtDistribution
import nz.nst.nasdaqscanner.core.BtStat
import nz.nst.nasdaqscanner.core.Fmt

private val BREAKDOWNS = listOf(
    "signal" to "Signal", "score" to "Score", "price" to "Price", "rvol" to "RVOL", "volume" to "Volume",
    "liquidity" to "Liquidity", "volatility" to "Volatility", "regime" to "Regime", "combos" to "Combinations",
)

/** Reads the stored weekly backtest (never computes on the phone or on request). */
@Composable
fun BacktestScreen(vm: AppViewModel) {
    val st by vm.backtest.collectAsState()
    var h by remember { mutableStateOf("5") }
    var dim by remember { mutableStateOf("signal") }
    val rep = st.data?.report
    LazyColumn(Modifier.fillMaxSize()) {
        item {
            Column(Modifier.padding(12.dp)) {
                Text("Backtesting", style = MaterialTheme.typography.titleMedium)
                Text("Point-in-time replay of the scanner's signals on stored history. Entry = next session open; " +
                        "net of costs and slippage. Past results only — NOT a guarantee or a prediction.",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        item {
            StateBox(rep != null && rep.error == null, st.loading, st.error ?: rep?.error, st.offline,
                st.data?.note ?: "No backtest yet. It runs weekly after the daily scan.") { vm.refreshBacktest() }
        }
        if (rep != null && rep.error == null) {
            val se = rep.signalEvaluation
            item {
                val c = rep.coverage
                Text("Run #${st.data?.run?.id} · computed ${Fmt.bothZones(rep.generatedAt, NZ)}\n" +
                        "Signals ${c.firstSignalSession} → ${c.lastSignalSession} (${c.signalSessions} sessions, ${c.symbols} symbols, " +
                        "${Fmt.int(c.events.toLong())} events; ${c.excludedCorporateAction} excluded as likely splits). " +
                        "Costs ${rep.config.costBps} bps + slippage ${rep.config.slippageBps} bps/side.",
                    style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(horizontal = 12.dp))
            }
            item {
                FlowRow(Modifier.padding(horizontal = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Hold:", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 10.dp))
                    rep.holdingPeriods.forEach { p -> FilterChip(h == "$p", { h = "$p" }, { Text("${p}d") }) }
                }
            }
            item {
                val cand = se.bySignal["daily_candidate"]?.get(h) ?: BtStat()
                val all = se.allEligible[h] ?: BtStat()
                SectionCard("Daily candidates, $h-session hold") {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Kpi("Signals", Fmt.int(cand.n.toLong()))
                        Kpi("Win rate", cand.winRate?.let { Fmt.pct(it, 1).removePrefix("+") } ?: Fmt.NA)
                        Kpi("Avg net", arrowPct(cand.meanNet))
                        Kpi("Median", arrowPct(cand.medianNet))
                    }
                    Spacer(Modifier.height(6.dp))
                    MetricLine("Profit factor", cand.profitFactor?.let { Fmt.num(it) } ?: Fmt.NA)
                    MetricLine("95% CI of the mean", cand.meanCi95?.let { "${Fmt.pct(it[0])} … ${Fmt.pct(it[1])}" } ?: Fmt.NA)
                    MetricLine("MFE / MAE (avg)", "${Fmt.pct(cand.mfeMean)} / ${Fmt.pct(cand.maeMean)}")
                    MetricLine("Benchmark: all eligible", arrowPct(all.meanNet), changeColor(all.meanNet))
                    if (cand.insufficientSample || cand.n < 30) Text("Sample too small (n < 30): do not draw conclusions.",
                        color = LocalMarketColors.current.warn, style = MaterialTheme.typography.labelSmall)
                }
            }
            item {
                FlowRow(Modifier.padding(horizontal = 10.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    BREAKDOWNS.forEach { (k, label) -> FilterChip(dim == k, { dim = k }, { Text(label) }) }
                }
            }
            item {
                val rows: Map<String, BtStat> = when (dim) {
                    "signal" -> se.bySignal.mapValues { it.value[h] ?: BtStat() }
                    "regime" -> se.byRegime.mapValues { it.value[h] ?: BtStat() }
                    "combos" -> se.topCombinations.mapValues { it.value[h] ?: BtStat() }
                    else -> se.byDimension[dim].orEmpty().mapValues { it.value[h] ?: BtStat() }
                }
                SectionCard("Performance by ${BREAKDOWNS.first { it.first == dim }.second.lowercase()} (${h}d, net)") {
                    Row {
                        listOf("Group" to 2.2f, "n" to 0.9f, "Win" to 1f, "Mean" to 1.2f, "vs all" to 1.2f).forEach { (t, w) ->
                            Text(t, Modifier.weight(w), style = MaterialTheme.typography.labelSmall, textAlign = if (t == "Group") TextAlign.Start else TextAlign.End)
                        }
                    }
                    HorizontalDivider()
                    rows.entries.sortedByDescending { it.value.n }.forEach { (g, s) ->
                        Row(Modifier.padding(vertical = 2.dp)) {
                            Text(g.replace('_', ' '), Modifier.weight(2.2f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                                style = MaterialTheme.typography.bodySmall,
                                color = if (s.insufficientSample) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.onSurface)
                            Text(Fmt.int(s.n.toLong()), Modifier.weight(0.9f), textAlign = TextAlign.End, style = MaterialTheme.typography.bodySmall)
                            Text(s.winRate?.let { Fmt.pct(it, 0).removePrefix("+") } ?: Fmt.NA, Modifier.weight(1f), textAlign = TextAlign.End, style = MaterialTheme.typography.bodySmall)
                            Text(arrowPct(s.meanNet), Modifier.weight(1.2f), textAlign = TextAlign.End, color = changeColor(s.meanNet), style = MaterialTheme.typography.bodySmall)
                            Text(arrowPct(s.excessVsAllEligible), Modifier.weight(1.2f), textAlign = TextAlign.End, color = changeColor(s.excessVsAllEligible), style = MaterialTheme.typography.bodySmall)
                        }
                    }
                    Text("Grey rows: fewer than 30 events (not meaningful).", style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item {
                val s = rep.strategy
                SectionCard("Strategy backtest (simulated rules)") {
                    Text(s.rules, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    EquityChart(s.equityCurve.map { it.equity }, s.equityCurve.map { it.benchmark })
                    MetricLine("Total return / benchmark", "${arrowPct(s.totalReturn)} / ${arrowPct(s.benchmarkTotalReturn)}")
                    MetricLine("Max drawdown / benchmark", "${Fmt.pct(s.maxDrawdown)} / ${Fmt.pct(s.benchmarkMaxDrawdown)}")
                    MetricLine("Sharpe / Sortino (annualised)", "${Fmt.num(s.sharpeAnnualised)} / ${Fmt.num(s.sortinoAnnualised)}")
                    MetricLine("Periods", s.periods.toString())
                    Text(s.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item {
                SectionCard("Return distribution (all eligible, 5 sessions, net)") { DistributionChart(se.distribution5d) }
            }
            item {
                val wf = rep.scoreAnalysis.walkForward
                val hk = if (h == "1" || h == "10") h else "5"
                SectionCard("Composite score: does it separate quality? (${hk}d)") {
                    listOf("in_sample" to "In-sample", "out_of_sample" to "Out-of-sample").forEach { (k, label) ->
                        val e = wf[k]?.get(hk)
                        Text("$label · IC ${Fmt.num(e?.icScore, 3)}", style = MaterialTheme.typography.labelMedium)
                        Row {
                            listOf("0-20", "20-40", "40-60", "60-80", "80-100").forEach { b ->
                                val band = e?.bands?.get(b)
                                Column(Modifier.weight(1f)) {
                                    Text(b, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    Text(arrowPct(band?.meanNet, 1), style = MaterialTheme.typography.bodySmall, color = changeColor(band?.meanNet))
                                    Text("n=${band?.n ?: 0}", style = MaterialTheme.typography.labelSmall)
                                }
                            }
                        }
                        Spacer(Modifier.height(4.dp))
                    }
                    Text(rep.scoreAnalysis.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item {
                SectionCard("Known limitations") { rep.limitations.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) } }
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

@Composable
private fun Kpi(label: String, value: String) {
    Column {
        Text(value, style = MaterialTheme.typography.titleMedium)
        Text(label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun EquityChart(eq: List<Double>, bm: List<Double>) {
    val acc = MaterialTheme.colorScheme.primary
    val grey = MaterialTheme.colorScheme.onSurfaceVariant
    if (eq.isEmpty()) { Text("No strategy periods yet.", style = MaterialTheme.typography.bodySmall); return }
    Row { Text("━ Strategy", color = acc, style = MaterialTheme.typography.labelSmall); Spacer(Modifier.width(12.dp))
        Text("┅ Benchmark", color = grey, style = MaterialTheme.typography.labelSmall) }
    Canvas(Modifier.fillMaxWidth().height(160.dp).semantics { contentDescription = "Equity curve versus benchmark" }) {
        val all = eq + bm
        val hi = all.max(); val lo = all.min()
        fun x(i: Int) = if (eq.size == 1) size.width / 2 else i * size.width / (eq.size - 1)
        fun y(v: Double) = if (hi == lo) size.height / 2 else (6 + (hi - v) / (hi - lo) * (size.height - 12)).toFloat()
        for (i in 1 until bm.size) drawLine(grey, Offset(x(i - 1), y(bm[i - 1])), Offset(x(i), y(bm[i])), 2f,
            pathEffect = PathEffect.dashPathEffect(floatArrayOf(8f, 6f)))
        for (i in 1 until eq.size) drawLine(acc, Offset(x(i - 1), y(eq[i - 1])), Offset(x(i), y(eq[i])), 3f)
    }
}

@Composable
private fun DistributionChart(d: BtDistribution) {
    val mc = LocalMarketColors.current
    if (d.counts.isEmpty()) { Text("No data.", style = MaterialTheme.typography.bodySmall); return }
    Canvas(Modifier.fillMaxWidth().height(120.dp).semantics { contentDescription = "Return distribution histogram" }) {
        val m = (d.counts.maxOrNull() ?: 1).coerceAtLeast(1)
        val bw = size.width / d.counts.size
        d.counts.forEachIndexed { i, c ->
            val h = c.toFloat() / m * size.height
            drawRect(if (d.edges[i] < 0) mc.down else mc.up, Offset(i * bw + 1, size.height - h), Size((bw - 2).coerceAtLeast(1f), h))
        }
    }
    Text("${Fmt.pct(d.edges.first(), 0)} … ${Fmt.pct(d.edges.last() + d.width, 0)} · tails: ${d.below} below, ${d.above} above",
        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}
