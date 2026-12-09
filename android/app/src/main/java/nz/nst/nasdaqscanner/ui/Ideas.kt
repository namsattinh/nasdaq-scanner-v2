@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.ui.text.style.TextAlign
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
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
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
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.IdeaDetail
import nz.nst.nasdaqscanner.core.IdeaRow
import nz.nst.nasdaqscanner.core.Ideas
import nz.nst.nasdaqscanner.core.PriceBar

/** Decision label with its colour AND a symbol + text (never colour alone). */
@Composable
fun DecisionBadge(decision: String?, action: String? = null) {
    if (decision == null) return
    val c = LocalMarketColors.current.decision(decision)
    val sym = Ideas.symbol(decision)
    Surface(shape = RoundedCornerShape(6.dp), color = c.copy(alpha = 0.18f)) {
        Text("$sym ${action ?: decision}", color = c, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold,
            modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp))
    }
}

@Composable
fun riskColor(level: String?): Color = when (level) {
    "HIGH" -> LocalMarketColors.current.down; "MEDIUM" -> LocalMarketColors.current.warn
    "LOW" -> MaterialTheme.colorScheme.onSurfaceVariant; else -> LocalMarketColors.current.neutral
}

/** Trade Ideas (0.8.0, simple): five groups, at most 5 stocks each, ranked by estimated buy/sell trades vs normal.
 *  Every value updates in place on refresh (stable keys, no spinner, no full-screen redraw). */
@Composable
fun IdeasScreen(vm: AppViewModel) {
    val st by vm.ideas.collectAsState()
    val horizon by vm.ideasHorizon.collectAsState()
    val sort by vm.ideasSort.collectAsState()
    val topN by vm.ideasTopN.collectAsState()
    val shadow by vm.ideasShowShadow.collectAsState()
    var more by remember { mutableStateOf(false) }
    val r = st.data
    val mc = LocalMarketColors.current
    PullToRefreshBox(isRefreshing = vm.manualRefreshing.collectAsState().value, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.ideasList) {
            item(key = "head") {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
                    Text("What you could do now", style = MaterialTheme.typography.titleMedium)
                    Text("Updated ${Fmt.bothZones(r?.evaluatedAt, NZ).substringBefore(" ·")} · prices delayed about 20 min · " +
                            if (r?.mode == "validated") "only proven signals" else "EXPERIMENTAL: not yet proven by the historical test",
                        style = MaterialTheme.typography.labelSmall, color = if (r?.mode == "validated") mc.up else mc.warn)
                    r?.portfolio?.warning?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = mc.warn) }
                    r?.emptyReason?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
                    if (r == null) StateBox(false, st.loading, st.error, st.offline, "Loading…") { vm.refreshNow() }
                }
            }
            Ideas.GROUPS.forEach { (label, colorKey, explain) ->
                val rows = r?.let { Ideas.list(it, label) }.orEmpty()
                item(key = "g|$label") {
                    Column(Modifier.padding(start = 12.dp, end = 12.dp, top = 10.dp)) {
                        Text("${Ideas.symbol(colorKey)} $label (${rows.size})", color = mc.decision(colorKey),
                            style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold)
                        Text(explain, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        if (r != null && rows.isEmpty()) Text(
                            if (label == "SELL" || label == "HOLD" || label == "SELL WATCH") {
                                if ((r.portfolio?.held ?: 0) == 0) "No holdings yet: import your Sharesies CSV in Portfolio." else "None right now."
                            } else "None right now.",
                            style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(vertical = 4.dp))
                    }
                }
                items(rows, key = { "$label|${it.symbol}" }) { x -> SimpleIdeaRow(x, label, colorKey, vm) }
            }
            item(key = "more") {
                Column(Modifier.padding(12.dp)) {
                    TextButton(onClick = { more = !more }) { Text(if (more) "Hide options" else "More options") }
                    if (more) {
                        IdeaControls(vm, r?.sortOptions?.get("buy").orEmpty(), r?.sortApplied?.get("buy"), horizon, sort, topN, shadow)
                        Text("Experimental = rule-based ideas that the historical test has not proven yet. " +
                                "Ratios like 18.2× are ESTIMATED buyer- or seller-initiated trades compared with the same time of day " +
                                "in earlier sessions. They are not orders and not a promise about the price.",
                            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            item(key = "end") { Spacer(Modifier.height(16.dp)) }
        }
    }
}

/** One line per stock: SYMBOL | STATE | $price | 18.2×  (+ one plain reason). */
@Composable
fun SimpleIdeaRow(x: IdeaRow, label: String, colorKey: String, vm: AppViewModel) {
    val mc = LocalMarketColors.current
    val c = mc.decision(colorKey)
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).clickable { vm.openDetail(x.symbol) },
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
            AdaptiveRow(minStartFraction = 0.3f, start = { FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.Center) {
                Text(x.symbol, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, maxLines = 1, softWrap = false)
                Surface(shape = RoundedCornerShape(6.dp), color = c.copy(alpha = 0.18f)) {
                    Text("${Ideas.symbol(colorKey)} ${x.action?.takeIf { label == "SELL" } ?: label}", color = c,
                        style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp), maxLines = 1)
                }
            } }) { Row(verticalAlignment = Alignment.CenterVertically) {
                Column(horizontalAlignment = Alignment.End) {
                    FlashText("D|${x.symbol}|price", "$" + Fmt.num(x.price), fontWeight = FontWeight.SemiBold)
                    Text(arrowPct(x.changePct) + " today", color = changeColor(x.changePct), style = MaterialTheme.typography.labelSmall,
                        textAlign = TextAlign.End)
                }
                Spacer(Modifier.width(10.dp))
                Column(horizontalAlignment = Alignment.End, modifier = Modifier.width(74.dp)) {
                    FlashText("I|${x.symbol}|ratio", Ideas.ratioText(x.ratio), color = c, fontWeight = FontWeight.Bold,
                        style = MaterialTheme.typography.titleMedium)
                    Text(Ideas.ratioCaption(x), style = MaterialTheme.typography.labelSmall, maxLines = 2,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            } }
            val reason = x.reasons.firstOrNull() ?: x.oneLine
            if (reason.isNotBlank()) Text(reason, style = MaterialTheme.typography.bodySmall)  // full reason: Vietnamese is longer, never cut
            FlowRow {
                Text(if (x.official) "Proven" else "Experimental", style = MaterialTheme.typography.labelSmall,
                    color = if (x.official) mc.up else mc.warn)
                if (x.owned && x.unrealisedPct != null) Text(" · your P/L ${arrowPct(x.unrealisedPct)}",
                    style = MaterialTheme.typography.labelSmall, color = changeColor(x.unrealisedPct))
                if (x.dataStale) Text(" · data old", style = MaterialTheme.typography.labelSmall, color = mc.down)
            }
        }
    }
}

@Composable
private fun IdeaControls(vm: AppViewModel, options: List<nz.nst.nasdaqscanner.core.SortOption>, applied: String?,
                         horizon: String, sort: String?, topN: Int, shadow: Boolean) {
    var sortOpen by remember { mutableStateOf(false) }
    var customOpen by remember { mutableStateOf(false) }
    Column(Modifier.padding(horizontal = 10.dp)) {
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Ideas.HORIZONS.forEach { (k, l) -> FilterChip(horizon == k, { vm.setIdeasHorizon(k) }, { Text(l, maxLines = 1, softWrap = false) }) }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Ideas.TOP_N.forEach { n -> FilterChip(topN == n, { vm.setIdeasTopN(n) }, { Text(Ideas.topLabel(n), maxLines = 1, softWrap = false) }) }
            FilterChip(topN !in Ideas.TOP_N, { customOpen = true }, {
                Text(if (topN !in Ideas.TOP_N) "Top $topN" else "Custom", maxLines = 1, softWrap = false) })
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            val eff = Ideas.effectiveSort(sort, options, applied)
            Column(Modifier.weight(1f)) {
                TextButton(onClick = { sortOpen = true }) {
                    Text("Sort: " + (options.firstOrNull { it.key == eff }?.label ?: "default"), maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                DropdownMenu(expanded = sortOpen, onDismissRequest = { sortOpen = false }) {
                    options.forEach { o ->
                        DropdownMenuItem(enabled = o.enabled, onClick = { vm.setIdeasSort(o.key); sortOpen = false }, text = {
                            Column {
                                Text(o.label + if (o.key == eff) " ✓" else "")
                                if (!o.enabled && o.reason != null) Text("Disabled: ${o.reason}", style = MaterialTheme.typography.labelSmall)
                            }
                        })
                    }
                }
            }
            Text("Experimental", style = MaterialTheme.typography.labelMedium)
            Spacer(Modifier.width(4.dp))
            Switch(shadow, { vm.setIdeasShowShadow(it) }, modifier = Modifier.semantics { contentDescription = "Show experimental (unvalidated) ideas" })
        }
    }
    if (customOpen) {
        var txt by remember { mutableStateOf(if (topN > 0) topN.toString() else "") }
        AlertDialog(onDismissRequest = { customOpen = false },
            confirmButton = { TextButton(onClick = {
                txt.toIntOrNull()?.let { vm.setIdeasTopN(it.coerceIn(1, Ideas.CUSTOM_MAX)) }; customOpen = false }) { Text("Apply") } },
            dismissButton = { TextButton(onClick = { customOpen = false }) { Text("Cancel") } },
            title = { Text("Custom list size") },
            text = { OutlinedTextField(txt, { txt = it.filter(Char::isDigit).take(4) }, label = { Text("Number of ideas") },
                singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)) })
    }
}

/** Compact idea row: rank, symbol, decision, price/change, strength, risk, relative trades, (validated) return, P/L. */
@Composable
fun IdeaRowItem(x: IdeaRow, vm: AppViewModel) {
    val mc = LocalMarketColors.current
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).clickable { vm.openDetail(x.symbol) },
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("${x.rank}", style = MaterialTheme.typography.labelMedium, modifier = Modifier.width(24.dp), maxLines = 1)
                Column(Modifier.weight(1f)) {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(x.symbol, style = MaterialTheme.typography.titleMedium, maxLines = 1)
                        DecisionBadge(x.decision, x.action)
                        if (!x.official) Badge("EXPERIMENTAL", textColor = mc.warn)
                        if (x.manualWatch) Badge("Manual")
                        if (x.dataStale) Badge("Data stale", textColor = mc.down)
                        if (x.pendingExit > 0) Badge("Weakening ${x.pendingExit}/2", textColor = mc.warn)
                    }
                    x.name?.let { Text(it, style = MaterialTheme.typography.labelSmall, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant) }
                }
                Column(horizontalAlignment = Alignment.End) {
                    FlashText("D|${x.symbol}|price", Fmt.num(x.price), fontWeight = FontWeight.SemiBold)
                    Text(arrowPct(x.changePct), color = changeColor(x.changePct), style = MaterialTheme.typography.labelSmall, maxLines = 1)
                }
            }
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(start = 24.dp, top = 2.dp)) {
                Text("Strength ${Fmt.num(if (x.decision == "SELL") x.bearish else x.bullish, 0)}", style = MaterialTheme.typography.labelSmall)
                Text(Ideas.riskText(x.riskLevel), style = MaterialTheme.typography.labelSmall, color = riskColor(x.riskLevel))
                Text("Trades ${Fmt.ratio(x.relativeTradeCount)} norm", style = MaterialTheme.typography.labelSmall)
                if (x.official) {
                    Text("Exp. net ${arrowPct(x.expectedNetReturn)}", style = MaterialTheme.typography.labelSmall, color = changeColor(x.expectedNetReturn))
                    Text("Win ${Fmt.pct(x.winRate, 0).removePrefix("+")}", style = MaterialTheme.typography.labelSmall)
                }
                if (x.owned && x.unrealisedPct != null)
                    Text("P/L ${arrowPct(x.unrealisedPct)}", style = MaterialTheme.typography.labelSmall, color = changeColor(x.unrealisedPct))
                Text("In ${x.decision} since ${Fmt.bothZones(x.firstDetected, NZ).substringBefore(" ·")}", style = MaterialTheme.typography.labelSmall)
                Text("Data ${Fmt.ago(Fmt.ageMinutes(x.dataThrough))}", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (x.oneLine.isNotBlank()) Text(x.oneLine, style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(start = 24.dp, top = 2.dp))
        }
    }
}

/** Decision analysis on the stock detail screen: plain language first, then the evidence. */
@Composable
fun IdeaSection(d: IdeaDetail?, bars: List<PriceBar>) {
    if (d == null) return
    val mc = LocalMarketColors.current
    SectionCard("Decision analysis") {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (d.decision != null) DecisionBadge(d.decision, d.action)
            else Text("No BUY / SELL / HOLD idea", style = MaterialTheme.typography.labelMedium)
            Spacer(Modifier.width(6.dp))
            if (d.decision != null) Badge(if (d.official) "VALIDATED" else "EXPERIMENTAL",
                textColor = if (d.official) mc.up else mc.warn)
        }
        Text("Validation: ${d.validation?.verdict ?: Fmt.NA}", style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        SimpleExplain(d)
        var adv by remember { mutableStateOf(false) }
        TextButton(onClick = { adv = !adv }) { Text(if (adv) "Hide advanced details" else "Advanced details") }
        if (adv) {
        val p = d.plain
        if (p != null) {
            SectionTitle("Why")
            (p.why.ifEmpty { listOf("No supporting evidence recorded") }).take(5).forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
            MetricLine("Why now", p.whyNow ?: Fmt.NA)
            MetricLine("Early or late", p.earlyOrLate ?: Fmt.NA)
            MetricLine("Potential", p.potential ?: Fmt.NA)
            if (p.evidenceAgainst.isNotEmpty()) { SectionTitle("Evidence against"); p.evidenceAgainst.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) } }
            if (p.risks.isNotEmpty()) { SectionTitle("Risks"); p.risks.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall, color = mc.warn) } }
            MetricLine("Invalidation", p.invalidation ?: Fmt.NA)
        }
        d.levels?.let { l ->
            SectionTitle("Levels (references, not forecasts)")
            MetricLine("Entry reference", Fmt.num(l.entryReference))
            MetricLine("Stop / exit reference", Fmt.num(l.stopReference))
            MetricLine("Resistance (20-session high)", Fmt.num(l.resistanceBreakoutLevel))
            MetricLine("20-day average", Fmt.num(l.sma20))
            l.targets.forEach { t -> MetricLine(t.label, Fmt.num(t.price), hint = "Scenario only, never certain") }
            if (l.rewardRisk != null) MetricLine("Reward / risk (2R scenario)", Fmt.num(l.rewardRisk, 1))
        }
        d.tradeActivity?.let { t ->
            SectionTitle("Trade activity (executed trades)")
            MetricLine("Executed trades (session)", Fmt.compact(t.executedTrades))
            MetricLine("Relative trade count (vs 20 sessions)", Fmt.ratio(t.relativeTradeCount))
            MetricLine("Trade count z-score", Fmt.num(t.tradeCountZ))
            MetricLine("Trade count acceleration (vs 5 sessions)", Fmt.ratio(t.tradeCountAccel))
            MetricLine("Average trade size (shares)", Fmt.num(t.avgTradeSize, 0))
            MetricLine("Relative trade size", Fmt.ratio(t.relativeTradeSize))
            Text(t.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            TradeCountChart(bars)
        }
        d.pressure?.let { pr ->
            SectionTitle("Buy / sell pressure (estimated)")
            MetricLine("Close location (−1 … +1)", Fmt.num(pr.closeLocation), changeColor(pr.closeLocation))
            MetricLine("Money flow CMF20", Fmt.num(pr.cmf20), changeColor(pr.cmf20))
            MetricLine("MFI14", Fmt.num(pr.mfi14, 1))
            MetricLine("Relative volume", Fmt.ratio(pr.rvol))
            MetricLine("Order flow imbalance", pr.orderFlowImbalance?.let { Fmt.num(it) } ?: "not available (no order data)")
            Text(pr.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        d.scores?.let { ScoreBars(it.bullish, it.bearish, it.risk) }
        d.validation?.takeIf { it.validated }?.stats?.let { s ->
            SectionTitle("Historical performance (validated)")
            s.forEach { (k, v) -> MetricLine(k.replace('_', ' '), v.toString()) }
        }
        d.costs?.let { c ->
            SectionTitle("Estimated costs (assumptions)")
            MetricLine("Brokerage per order (US$${Fmt.num(c.orderUsd, 0)} order)", "US$" + Fmt.num(c.brokeragePerOrderUsd))
            MetricLine("FX fee each way", Fmt.pct(c.fxPctEachWay, 2).removePrefix("+"))
            MetricLine("Slippage each way", "${Fmt.num(c.slippageBpsEachWay, 0)} bps")
            MetricLine("Round trip total", Fmt.pct(c.roundTripPct, 2).removePrefix("+"))
        }
        d.data?.let { x ->
            SectionTitle("Data")
            MetricLine("Source", x.source ?: Fmt.NA)
            MetricLine("Data through", Fmt.bothZones(x.dataThrough, NZ))
            MetricLine("Coverage", Fmt.pct(x.coverage, 0).removePrefix("+"))
            if (x.unavailable.isNotEmpty()) Text("Not available: " + x.unavailable.joinToString(", "), style = MaterialTheme.typography.labelSmall)
        }
        d.position?.let { po ->
            SectionTitle("Your position")
            MetricLine("Shares", Fmt.num(po.shares, 4))
            MetricLine("Average cost", "US$" + Fmt.num(po.avgCost))
            MetricLine("Unrealised P/L", "US$" + Fmt.num(po.unrealised) + " (" + arrowPct(po.unrealisedPct) + ")", changeColor(po.unrealised))
        }
        d.stateInfo?.let { si ->
            MetricLine("In this state since", Fmt.bothZones(si.firstDetected, NZ))
            MetricLine("Last evaluated", Fmt.bothZones(si.lastEvaluated, NZ))
            MetricLine("Valid until (unless re-confirmed)", Fmt.bothZones(si.validUntil, NZ))
        }
        if (d.history.isNotEmpty()) {
            SectionTitle("Signal history (latest first)")
            d.history.filter { it.mode == "experimental" }.take(20).forEach { t ->
                Column(Modifier.padding(vertical = 2.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(Fmt.bothZones(t.at, NZ).substringBefore(" ·"), style = MaterialTheme.typography.labelSmall,
                            modifier = Modifier.width(96.dp))
                        Text(Ideas.transitionLabel(t), color = mc.decision(t.newState), fontWeight = FontWeight.SemiBold,
                            style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                        Text(t.price?.let { "\$" + Fmt.num(it) } ?: "", style = MaterialTheme.typography.labelSmall)
                    }
                    if (t.reason.isNotBlank()) Text(t.reason, style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(start = 96.dp))
                }
            }
        }
        }
        Text("Research aid from delayed data. Not financial advice or a trading instruction. No orders are placed.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
    }
}

/** Plain-language answers for a non-expert: why, how much more buying/selling, price, for/against, freshness, proof. */
@Composable
private fun SimpleExplain(d: IdeaDetail) {
    val mc = LocalMarketColors.current
    val f = d.flow
    val p = d.plain
    @Composable fun Q(q: String, a: String, color: Color = Color.Unspecified) {
        Column(Modifier.padding(vertical = 3.dp)) {
            Text(q, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(a, style = MaterialTheme.typography.bodyMedium, color = color)
        }
    }
    Q("Why was it picked?", (p?.why?.take(2)?.joinToString("; ")).takeUnless { it.isNullOrBlank() } ?: "No clear reason recorded")
    Q("How much more buying or selling than normal?",
        if (f != null && (f.brtc != null || f.srtc != null))
            "About ${Ideas.ratioText(f.brtc)} the usual number of buy trades and ${Ideas.ratioText(f.srtc)} the usual sell trades " +
                "for this time of day (${f.buyPct?.let { Fmt.num(it, 0) } ?: "?"}% of trades were buys, estimated)."
        else if (f != null) "Being measured: needs at least 10 earlier sessions for comparison (has ${f.baselineSessions})."
        else "Not measured yet for this stock.")
    Q("What did the price do?", d.levels?.price?.let { "Last price $" + Fmt.num(it) } ?: Fmt.NA)
    Q("What supports it?", p?.evidenceFor?.take(3)?.joinToString("; ")?.ifBlank { null } ?: "Nothing specific", mc.up)
    Q("What could make it wrong?", ((p?.evidenceAgainst.orEmpty() + p?.risks.orEmpty()).take(3).joinToString("; ")).ifBlank {
        "Prices can move against any signal" }, mc.down)
    Q("How fresh is the data?", "Data up to ${Fmt.bothZones(d.data?.dataThrough, NZ)} · delayed at least 20 min (not live prices)")
    Q("Has this signal been proven?", if (d.official) "Yes: it passed the historical test (still not a guarantee)."
        else "Not yet: experimental. The historical test has not shown that it works.", if (d.official) mc.up else mc.warn)
}

/** Executed trades per daily bar with the 20-bar average as a baseline line. Nothing drawn without data. */
@Composable
fun TradeCountChart(bars: List<PriceBar>) {
    val pts = bars.takeLast(60).map { it.tradeCount?.toDouble() }
    if (pts.count { it != null } < 5) {
        Text("Trade count chart: not enough bars with trade counts.", style = MaterialTheme.typography.labelSmall); return
    }
    val mc = LocalMarketColors.current
    val max = pts.filterNotNull().maxOrNull()?.takeIf { it > 0 } ?: return
    val base = pts.takeLast(21).dropLast(1).filterNotNull().takeIf { it.size >= 10 }?.average()
    val barColor = MaterialTheme.colorScheme.primary
    Canvas(Modifier.fillMaxWidth().height(72.dp).padding(vertical = 4.dp)
        .semantics { contentDescription = "Executed trades per session, last ${pts.size} sessions" }) {
        val w = size.width / pts.size
        pts.forEachIndexed { i, v ->
            if (v != null) {
                val h = (v / max).toFloat() * size.height
                drawRect(barColor.copy(alpha = 0.7f), Offset(i * w + 1f, size.height - h), Size((w - 2f).coerceAtLeast(1f), h))
            }
        }
        if (base != null) {
            val y = size.height - (base / max).toFloat() * size.height
            drawLine(mc.warn, Offset(0f, y), Offset(size.width, y), strokeWidth = 2f)
        }
    }
    Text("Bars: executed trades per session · line: 20-session average", style = MaterialTheme.typography.labelSmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant)
}

/** Compact BUY/SELL/HOLD summary for the dashboard. */
@Composable
fun IdeasSummary(vm: AppViewModel) {
    val st by vm.ideas.collectAsState()
    val r = st.data ?: return
    Compact(title = "Trade Ideas", action = { TextButton(onClick = { vm.selectTab(Tab.IDEAS) }) { Text("Open", maxLines = 1) } }) {
        val mc = LocalMarketColors.current
        FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Ideas.DECISIONS.forEach { d ->
                val k = d.lowercase()
                Text("${Ideas.symbol(d)} $d ${r.officialCounts[k] ?: 0}" +
                        " (+${r.shadowCounts[k] ?: 0} exp.)", color = mc.decision(d), style = MaterialTheme.typography.labelMedium)
            }
        }
        Text("Only validated ideas are official. Experimental ideas are still being tested.", style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedButton(onClick = { vm.selectTab(Tab.PORTFOLIO) }, modifier = Modifier.padding(top = 4.dp)) { Text("Holdings: ${r.portfolio?.held ?: 0}") }
    }
}
