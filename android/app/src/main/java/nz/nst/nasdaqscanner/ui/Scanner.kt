@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.ResultRow
import nz.nst.nasdaqscanner.core.ScanFilter

@Composable
fun ScannerScreen(vm: AppViewModel) {
    val mode by vm.scannerMode.collectAsState()
    Column(Modifier.fillMaxSize()) {
        // One consistent, scrollable tab row for all modes (no squeezed segmented buttons on narrow screens).
        androidx.compose.material3.ScrollableTabRow(selectedTabIndex = mode.ordinal, edgePadding = 8.dp) {
            ScannerMode.entries.forEach { m ->
                androidx.compose.material3.Tab(selected = mode == m, onClick = { vm.setScannerMode(m) },
                    text = { Text(m.label, maxLines = 1, softWrap = false) })
            }
        }
        when {
            mode.usesSetups -> SetupModeList(vm, mode)
            mode == ScannerMode.DAILY -> DailyScanner(vm)
            else -> IntradayScanner(vm)
        }
    }
}

@Composable
private fun DailyScanner(vm: AppViewModel) {
    val st by vm.ranking.collectAsState()
    val f by vm.filter.collectAsState()
    var showFilters by remember { mutableStateOf(false) }
    val rows = st.data?.rows?.let { f.apply(it) }
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.dailyList) {
            item {
                val run = st.data?.run
                Column(Modifier.padding(horizontal = 12.dp, vertical = 4.dp)) {
                    Text("Session ${run?.sessionDate ?: Fmt.NA} ET · data through ${Fmt.bothZones(run?.dataThrough, NZ)}",
                        style = MaterialTheme.typography.labelMedium)
                    Text("Ranked by composite score 0–100: a documented ranking, NOT a probability. " +
                            "${rows?.size ?: 0} of ${st.data?.rows?.size ?: 0} shown.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (st.data?.scored == 0 && !st.data?.rows.isNullOrEmpty())
                        Text("No scores in this scan: it was computed before the score existed. Rows are ordered by RVOL; " +
                                "the next daily scan recomputes them. A dash means \"not computed\", never zero.",
                            style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
                    // FlowRow: chips wrap to a new line instead of squeezing their text letter by letter.
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.Center) {
                        FilterChip(f.candidatesOnly, { vm.filter.value = f.copy(candidatesOnly = !f.candidatesOnly) }, { Text("Candidates", maxLines = 1, softWrap = false) })
                        FilterChip(f.breakoutOnly, { vm.filter.value = f.copy(breakoutOnly = !f.breakoutOnly) }, { Text("Breakouts", maxLines = 1, softWrap = false) })
                        TextButton(onClick = { showFilters = !showFilters }) {
                            Text(if (f.activeCount > 0) "Filters (${f.activeCount})" else "Filters", maxLines = 1, softWrap = false) }
                    }
                    PresetRow(vm)
                    if (showFilters) FilterPanel(vm, f) { vm.filter.value = it }
                }
            }
            item { StateBox(st.data != null, st.loading, st.error, st.offline, "No daily scan yet. It runs after each US session (about 11:35 NZ).") { vm.refreshNow() } }
            if (rows != null) {
                if (rows.isEmpty() && st.data!!.rows.isNotEmpty()) item { Text("No stock matches these filters.", Modifier.padding(16.dp)) }
                items(rows, key = { it.symbol }) { r -> StockRow(r, false, vm) }
            }
        }
    }
}

@Composable
private fun IntradayScanner(vm: AppViewModel) {
    val st by vm.intraday.collectAsState()
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.intradayList) {
            item {
                Text("Top 10 from the last daily scan (production rule unchanged). 5-min regular-session bars, delayed ≥20 min. " +
                        "Data through ${Fmt.bothZones(st.data?.run?.dataThrough, NZ)}.",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
            }
            item {
                val tracked = st.data?.tracked.orEmpty()
                val empty = if (tracked.isEmpty()) "No symbols selected yet (the daily scan picks them)."
                else "Tracking ${tracked.joinToString(" ") { it.symbol }}. Bars appear during the US session (from about 03:30 NZ, plus the delay)."
                StateBox(!st.data?.rows.isNullOrEmpty(), st.loading, st.error, st.offline, empty) { vm.refreshNow() }
            }
            items(st.data?.rows.orEmpty(), key = { it.symbol }) { r -> StockRow(r, true, vm) }
        }
    }
}

/** Compact stock row; tap to expand more metrics and quick actions (watchlist, chart). */
@Composable
fun StockRow(r: ResultRow, intraday: Boolean, vm: AppViewModel) {
    var expanded by remember(r.symbol) { mutableStateOf(false) }
    val wl by vm.watchlist.collectAsState()
    val watched = wl.data?.any { it.symbol == r.symbol } == true
    val p = if (intraday) "I" else "D"
    val m = r.metrics
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).animateContentSize().clickable { expanded = !expanded },
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            // Level 1: identity + research state (left), price + change (right), score badge.
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(r.symbol, style = MaterialTheme.typography.titleMedium, maxLines = 1)
                        Spacer(Modifier.width(6.dp))
                        StateBadge(m.setup?.state?.state)
                    }
                    Text(((if (intraday) r.rank else r.scoreRank ?: r.rank)?.let { "#$it" } ?: "unranked") +
                            (if (r.candidate) " · candidate" else ""),
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
                }
                Column(horizontalAlignment = Alignment.End) {
                    FlashText("$p|${r.symbol}|price", Fmt.num(r.price))
                    val chg = if (intraday) m.momentum15m else r.changePct
                    FlashText("$p|${r.symbol}|change", arrowPct(chg), color = changeColor(chg), fontWeight = FontWeight.SemiBold)
                }
                if (!intraday) { Spacer(Modifier.width(8.dp)); ScoreBadge(r.score, "$p|${r.symbol}|score") }
            }
            // Level 2: key numbers; wraps instead of truncating at large font scales.
            FlowRow(Modifier.padding(top = 3.dp), verticalArrangement = Arrangement.Center) {
                Lbl("RVOL"); FlashText("$p|${r.symbol}|rvol", Fmt.ratio(if (intraday) m.rvolSlot else r.rvol), style = MaterialTheme.typography.bodySmall)
                Lbl(if (intraday) "Spike" else "Vol z"); FlashText("$p|${r.symbol}|spike", if (intraday) Fmt.ratio(m.spike) else Fmt.num(m.signals?.volumeZ, 1), style = MaterialTheme.typography.bodySmall)
                Lbl("Press.(est)"); FlashText("$p|${r.symbol}|pressure", Fmt.num(m.closeLocation), color = changeColor(m.closeLocation), style = MaterialTheme.typography.bodySmall)
                Lbl("Vol"); FlashText("$p|${r.symbol}|volume", Fmt.compact(r.volume?.toDouble()), style = MaterialTheme.typography.bodySmall)
            }
            if (!intraday) BadgeRow(signalBadges(r))
            if (expanded) {
                Spacer(Modifier.height(6.dp))
                if (intraday) {
                    MetricLine("Bar time", Fmt.bothZones(m.barTs, NZ))
                    MetricLine("VWAP / price vs VWAP", "${Fmt.num(m.vwap)} / ${arrowPct(m.priceVsVwap)}")
                    MetricLine("CMF 20 / MFI 14", "${Fmt.num(m.cmf20)} / ${Fmt.num(m.mfi14, 1)}")
                } else {
                    MetricLine("Volume accel. (3d/20d)", Fmt.ratio(m.signals?.volumeAcceleration))
                    MetricLine("Price accel. / ROC5", "${arrowPct(m.signals?.priceAcceleration)} / ${arrowPct(m.signals?.roc5)}")
                    MetricLine("Gap / ATR14", "${arrowPct(m.signals?.gapPct)} / ${Fmt.pct(m.signals?.atr14Pct).removePrefix("+")}")
                    MetricLine("CMF 20 / MFI 14", "${Fmt.num(m.cmf20)} / ${Fmt.num(m.mfi14, 1)}")
                    MetricLine("Liquidity (avg20 $)", Fmt.compact(m.signals?.avg20DollarVolume))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { vm.openDetail(r.symbol, r) }) { Text("Chart & details") }
                    OutlinedButton(onClick = { if (watched) vm.removeWatch(r.symbol) else vm.addWatch(r.symbol) }) {
                        Text(if (watched) "★ Watching" else "☆ Watch")
                    }
                }
            }
        }
    }
}

@Composable
private fun Lbl(t: String) {
    Text(" $t ", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
        maxLines = 1, overflow = TextOverflow.Clip)
}

fun signalBadges(r: ResultRow): List<String> {
    val s = r.metrics.signals
    return buildList {
        if (r.candidate) add("Candidate")
        if (s?.breakoutUp == true) add("▲ Breakout")
        if (s?.breakoutDown == true) add("▼ Breakdown")
        if (s?.unusualVolume == true) add("Unusual vol")
        if (s?.gapUp == true) add("▲ Gap up")
        if (s?.gapDown == true) add("▼ Gap down")
        if (s?.consolidating == true) add("After consolidation")
        if (s?.overextendedUp == true) add("⚠ Stretched ≥3 ATR above SMA20")
        if (s?.overextendedDown == true) add("⚠ Stretched ≥3 ATR below SMA20")
    }
}

@Composable
private fun PresetRow(vm: AppViewModel) {
    val presets by vm.presets.collectAsState()
    if (presets.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        presets.forEach { p ->
            InputChip(selected = vm.filter.value == p.filter, onClick = { vm.filter.value = p.filter },
                label = { Text(p.name) }, trailingIcon = {
                    Text("✕", modifier = Modifier.clickable { vm.deletePreset(p.name) }.padding(2.dp))
                })
        }
    }
}

@Composable
private fun FilterPanel(vm: AppViewModel, f: ScanFilter, onChange: (ScanFilter) -> Unit) {
    fun d(s: String): Double? = s.trim().replace(',', '.').toDoubleOrNull()
    var presetName by remember { mutableStateOf("") }
    Card(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Column(Modifier.padding(10.dp)) {
            Row {
                NumField("Min price", f.minPrice, Modifier.weight(1f)) { onChange(f.copy(minPrice = d(it))) }
                Spacer(Modifier.width(6.dp))
                NumField("Max price", f.maxPrice, Modifier.weight(1f)) { onChange(f.copy(maxPrice = d(it))) }
            }
            Row {
                NumField("Min RVOL", f.minRvol, Modifier.weight(1f)) { onChange(f.copy(minRvol = d(it))) }
                Spacer(Modifier.width(6.dp))
                NumField("Min score", f.minScore, Modifier.weight(1f)) { onChange(f.copy(minScore = d(it))) }
            }
            Row {
                NumField("Min $ vol (M)", f.minDollarVolume?.div(1e6), Modifier.weight(1f)) { onChange(f.copy(minDollarVolume = d(it)?.times(1e6))) }
                Spacer(Modifier.width(6.dp))
                NumField("Max ATR %", f.maxAtrPct?.times(100), Modifier.weight(1f)) { onChange(f.copy(maxAtrPct = d(it)?.div(100))) }
            }
            Text("Direction", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ScanFilter.Direction.entries.forEach { d ->
                    FilterChip(f.direction == d, { onChange(f.copy(direction = d)) }, { Text(d.name.lowercase()) })
                }
            }
            Text("Signals", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FilterChip(f.unusualVolumeOnly, { onChange(f.copy(unusualVolumeOnly = !f.unusualVolumeOnly)) }, { Text("Unusual volume") })
                FilterChip(f.gapOnly, { onChange(f.copy(gapOnly = !f.gapOnly)) }, { Text("Gaps") })
                FilterChip(f.consolidationOnly, { onChange(f.copy(consolidationOnly = !f.consolidationOnly)) }, { Text("After consolidation") })
            }
            Text("Sort by", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ScanFilter.SortKey.entries.forEach { k ->
                    FilterChip(f.sort == k, { onChange(f.copy(sort = k)) }, { Text(k.name.lowercase().replace('_', ' ')) })
                }
            }
            OutlinedTextField(f.query, { onChange(f.copy(query = it)) }, label = { Text("Symbol contains") }, singleLine = true,
                modifier = Modifier.fillMaxWidth(), keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(presetName, { presetName = it.take(30) }, label = { Text("Save as preset") }, singleLine = true,
                    modifier = Modifier.weight(1f))
                TextButton(onClick = { vm.savePreset(presetName); presetName = "" }, enabled = presetName.isNotBlank()) { Text("Save") }
            }
            TextButton(onClick = { onChange(ScanFilter(sort = f.sort)) }) { Text("Reset filters") }
            Text("A stock with a missing value never passes a filter on that value.",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun NumField(label: String, value: Double?, modifier: Modifier, onChange: (String) -> Unit) {
    var text by remember(label, value == null) { mutableStateOf(value?.let { if (it % 1.0 == 0.0) it.toLong().toString() else it.toString() } ?: "") }
    OutlinedTextField(text, { text = it; onChange(it) }, label = { Text(label) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
}
