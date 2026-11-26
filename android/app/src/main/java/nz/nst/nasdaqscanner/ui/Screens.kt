@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.BuildConfig
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.EvalStats
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.ScanFilter
import nz.nst.nasdaqscanner.core.Signals

@Composable
fun AppRoot(vm: AppViewModel) {
    val loggedIn by vm.loggedIn.collectAsState()
    val detail by vm.detail.collectAsState()
    when {
        !loggedIn -> LoginScreen(vm)
        detail != null -> DetailScreen(vm)
        else -> MainScreen(vm)
    }
}

// ------------------------------------------------------------------------------------------------ login
@Composable
fun LoginScreen(vm: AppViewModel) {
    var token by remember { mutableStateOf("") }
    val err by vm.loginError.collectAsState()
    val busy by vm.loginBusy.collectAsState()
    Column(Modifier.fillMaxSize().padding(24.dp).imePadding().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.Center) {
        Text("NASDAQ Scanner", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Text("Personal NASDAQ stock scanner · delayed SIP data, not realtime · no trading",
            color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(24.dp))
        OutlinedTextField(
            value = token, onValueChange = { token = it }, singleLine = true,
            label = { Text("Dashboard access token") },
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false,
                capitalization = KeyboardCapitalization.None),
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(12.dp))
        Button(onClick = { vm.login(token); token = "" }, enabled = !busy && token.isNotBlank(),
            modifier = Modifier.fillMaxWidth()) { Text(if (busy) "Checking…" else "Sign in") }
        if (err != null) Text(err!!, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(top = 8.dp))
        Spacer(Modifier.height(16.dp))
        Text("Use the same token as the web dashboard. It is checked with the server, then stored on this phone " +
                "encrypted by an Android Keystore key. It is never shown or logged.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text("Server: ${vm.backendUrl()}", style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
    }
}

// ------------------------------------------------------------------------------------------------ main
@Composable
fun MainScreen(vm: AppViewModel) {
    val tab by vm.tab.collectAsState()
    val market by vm.market.collectAsState()
    var showSettings by remember { mutableStateOf(false) }
    var showSearch by remember { mutableStateOf(false) }
    Scaffold(
        topBar = {
            TopAppBar(title = { Text("NASDAQ Scanner") }, actions = {
                IconButton(onClick = { showSearch = true }) { Icon(Icons.Filled.Search, "Search") }
                IconButton(onClick = { vm.refreshTab() }) { Icon(Icons.Filled.Refresh, "Refresh") }
                IconButton(onClick = { showSettings = true }) { Icon(Icons.Filled.Settings, "Settings") }
            })
        },
        bottomBar = {
            NavigationBar {
                Tab.entries.forEach { t ->
                    NavigationBarItem(selected = tab == t, onClick = { vm.selectTab(t) }, label = { Text(t.label) },
                        icon = { Icon(when (t) {
                            Tab.SCANNER -> Icons.Filled.Home; Tab.INTRADAY -> Icons.AutoMirrored.Filled.List
                            Tab.ALERTS -> Icons.Filled.Notifications; Tab.WATCHLIST -> Icons.Filled.Star
                            Tab.ANALYSIS -> Icons.Filled.DateRange }, t.label) })
                }
            }
        },
    ) { pad ->
        Column(Modifier.padding(pad).fillMaxSize()) {
            FreshnessBanner(market.data, market.loading && market.data == null)
            when (tab) {
                Tab.SCANNER -> ScannerTab(vm)
                Tab.INTRADAY -> IntradayTab(vm)
                Tab.ALERTS -> AlertsTab(vm)
                Tab.WATCHLIST -> WatchlistTab(vm)
                Tab.ANALYSIS -> AnalysisTab(vm)
            }
        }
    }
    if (showSettings) SettingsDialog(vm) { showSettings = false }
    if (showSearch) SearchDialog(vm) { showSearch = false }
}

@Composable
fun ScannerTab(vm: AppViewModel) {
    val st by vm.ranking.collectAsState()
    val f by vm.filter.collectAsState()
    var showFilters by remember { mutableStateOf(false) }
    val rows = st.data?.rows?.let { f.apply(it) }
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshTab() }) {
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                val run = st.data?.run
                Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
                    Text(if (run == null) "Daily scan" else "Daily scan · session ${run.sessionDate} (ET) · ${run.feed.uppercase()} delayed",
                        fontWeight = FontWeight.SemiBold)
                    Text("Ranked by composite score 0–100 (a documented ranking, NOT a probability). " +
                            "${rows?.size ?: 0} of ${st.data?.rows?.size ?: 0} shown.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        FilterChip(selected = f.candidatesOnly, onClick = { vm.filter.value = f.copy(candidatesOnly = !f.candidatesOnly) },
                            label = { Text("Candidates") })
                        Spacer(Modifier.width(6.dp))
                        FilterChip(selected = f.breakoutOnly, onClick = { vm.filter.value = f.copy(breakoutOnly = !f.breakoutOnly) },
                            label = { Text("Breakouts") })
                        Spacer(Modifier.weight(1f))
                        TextButton(onClick = { showFilters = !showFilters }) {
                            Text(if (f.activeCount > 0) "Filters (${f.activeCount})" else "Filters")
                        }
                    }
                    if (showFilters) FilterPanel(f) { vm.filter.value = it }
                }
            }
            item {
                StateBox(st.data != null, st.loading, st.error, st.offline,
                    "No daily scan yet. It runs after each US session (about 11:35 NZ).") { vm.refreshRanking() }
            }
            if (rows != null) {
                if (rows.isEmpty() && st.data!!.rows.isNotEmpty()) item {
                    Text("No stock matches these filters.", Modifier.padding(16.dp))
                }
                items(rows, key = { it.symbol }) { r -> StockRowCard(r, intraday = false) { vm.openDetail(r.symbol, r) } }
            }
        }
    }
}

@Composable
fun FilterPanel(f: ScanFilter, onChange: (ScanFilter) -> Unit) {
    fun d(s: String): Double? = s.trim().replace(',', '.').toDoubleOrNull()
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
                NumField("Min $ vol (M)", f.minDollarVolume?.div(1e6), Modifier.weight(1f)) {
                    onChange(f.copy(minDollarVolume = d(it)?.times(1e6))) }
                Spacer(Modifier.width(6.dp))
                NumField("Max ATR %", f.maxAtrPct?.times(100), Modifier.weight(1f)) {
                    onChange(f.copy(maxAtrPct = d(it)?.div(100))) }
            }
            Text("Direction", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = 6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ScanFilter.Direction.entries.forEach { d ->
                    FilterChip(selected = f.direction == d, onClick = { onChange(f.copy(direction = d)) }, label = { Text(d.name.lowercase()) })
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
                    FilterChip(selected = f.sort == k, onClick = { onChange(f.copy(sort = k)) },
                        label = { Text(k.name.lowercase().replace('_', ' ')) })
                }
            }
            OutlinedTextField(f.query, { onChange(f.copy(query = it)) }, label = { Text("Symbol contains") }, singleLine = true,
                modifier = Modifier.fillMaxWidth(),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
            TextButton(onClick = { onChange(ScanFilter(sort = f.sort)) }) { Text("Clear filters") }
            Text("A stock with a missing value never passes a filter on that value.",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun NumField(label: String, value: Double?, modifier: Modifier, onChange: (String) -> Unit) {
    var text by remember(label) { mutableStateOf(value?.let { if (it % 1.0 == 0.0) it.toLong().toString() else it.toString() } ?: "") }
    OutlinedTextField(text, { text = it; onChange(it) }, label = { Text(label) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal))
}

@Composable
fun IntradayTab(vm: AppViewModel) {
    val st by vm.intraday.collectAsState()
    val market by vm.market.collectAsState()
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshTab() }) {
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
                    Text("Intraday top 10 (from the last daily scan)", fontWeight = FontWeight.SemiBold)
                    Text("5-min regular-session bars, delayed ≥${market.data?.data?.feedDelayMinutes ?: 20} min. " +
                            "Data through ${Fmt.bothZones(st.data?.run?.dataThrough, NZ)}.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
            item {
                val tracked = st.data?.tracked.orEmpty()
                val empty = if (tracked.isEmpty()) "No symbols selected yet (the daily scan picks them)."
                else "Tracking ${tracked.joinToString(" ") { it.symbol }}. No intraday bars yet — they appear during " +
                        "the US session (from about 03:30 NZ, plus the data delay)."
                StateBox(!st.data?.rows.isNullOrEmpty(), st.loading, st.error, st.offline, empty) { vm.refreshIntraday() }
            }
            items(st.data?.rows.orEmpty(), key = { it.symbol }) { r -> StockRowCard(r, intraday = true) { vm.openDetail(r.symbol, r) } }
        }
    }
}

@Composable
fun AlertsTab(vm: AppViewModel) {
    val st by vm.alerts.collectAsState()
    val showSup by vm.showSuppressed.collectAsState()
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshTab() }) {
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Row(Modifier.padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("Alerts (delayed data)", fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
                    Text("Show hidden", style = MaterialTheme.typography.labelMedium)
                    Switch(checked = showSup, onCheckedChange = { vm.toggleSuppressed() })
                }
            }
            item { StateBox(!st.data.isNullOrEmpty(), st.loading, st.error, st.offline, "No alerts.") { vm.refreshAlerts() } }
            items(st.data.orEmpty(), key = { it.id }) { a -> AlertCard(a, vm) }
        }
    }
}

@Composable
fun AlertCard(a: Alert, vm: AppViewModel) {
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp).clickable { vm.openDetail(a.symbol) }) {
        Column(Modifier.padding(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(a.symbol, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                Spacer(Modifier.width(8.dp))
                Text(a.kind.replace('_', ' '), style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.weight(1f))
                TextButton(onClick = { vm.setSuppressed(a, !a.suppressed) }) { Text(if (a.suppressed) "Unhide" else "Hide") }
            }
            Text("${Fmt.bothZones(a.createdAt, NZ)} · score ${Fmt.num(a.score)} · ${a.quality} · ${a.feed.uppercase()} delayed",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            val reason = a.details?.get("suppressed_reason")?.toString()?.trim('"')
            if (a.suppressed && reason != null) Text(reason, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
fun WatchlistTab(vm: AppViewModel) {
    val st by vm.watchlist.collectAsState()
    var sym by remember { mutableStateOf("") }
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshTab() }) {
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(sym, { sym = it.uppercase().filter(Char::isLetter).take(5) }, label = { Text("Add symbol") },
                        singleLine = true, modifier = Modifier.weight(1f),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
                    Spacer(Modifier.width(8.dp))
                    Button(onClick = { vm.addWatch(sym); sym = "" }, enabled = sym.isNotEmpty()) { Text("Add") }
                }
            }
            item { StateBox(!st.data.isNullOrEmpty(), st.loading, st.error, st.offline, "Your watchlist is empty.") { vm.refreshWatchlist() } }
            items(st.data.orEmpty(), key = { it.symbol }) { w ->
                Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp).clickable { vm.openDetail(w.symbol) }) {
                    Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(w.symbol, fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                            Text(w.name ?: "", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                            if (w.note.isNotBlank()) Text(w.note, style = MaterialTheme.typography.labelSmall)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(Fmt.num(w.lastClose), fontWeight = FontWeight.SemiBold)
                            Text(w.lastSession ?: Fmt.NA, style = MaterialTheme.typography.labelSmall)
                        }
                        IconButton(onClick = { vm.removeWatch(w.symbol) }) { Icon(Icons.Filled.Delete, "Remove ${w.symbol}") }
                    }
                }
            }
        }
    }
}

@Composable
fun AnalysisTab(vm: AppViewModel) {
    val st by vm.evaluation.collectAsState()
    val rep = st.data?.report
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshTab() }) {
        LazyColumn(Modifier.fillMaxSize().padding(horizontal = 12.dp)) {
            item {
                Text("Historical signal analysis", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 8.dp))
                Text("Point-in-time backtest of the daily rules: entry = next session open, exit = close after h sessions. " +
                        "Past results only, before costs. Not a prediction or a trading recommendation.",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            item {
                StateBox(rep != null && rep.error == null, st.loading, st.error ?: rep?.error, st.offline,
                    st.data?.note ?: "No evaluation yet (it is recomputed weekly after the daily scan).") { vm.refreshEvaluation() }
            }
            if (rep != null && rep.error == null) {
                item {
                    Text("Signals ${rep.signalRange?.start} → ${rep.signalRange?.end} (${rep.signalRange?.sessions} sessions) · " +
                            "${rep.symbolsScanned} symbols · updated ${Fmt.bothZones(rep.generatedAt, NZ)}",
                        style = MaterialTheme.typography.labelSmall)
                }
                listOf("all" to "Candidates (all)", "up" to "Candidates, up-move", "down" to "Candidates, down-move").forEach { (k, label) ->
                    rep.candidates[k]?.let { byH -> item { EvalTable(label, byH, rep.horizonsSessions) } }
                }
                item { EvalTable("Baseline: all eligible stocks", rep.baselineEligible, rep.horizonsSessions) }
                if (rep.scoreBuckets.isNotEmpty()) {
                    item { SectionTitle("By composite score band (how each band behaved in the past)") }
                    rep.scoreBuckets.forEach { (band, byH) -> item { EvalTable("Score $band", byH, rep.horizonsSessions) } }
                }
                item {
                    SectionTitle("Limitations")
                    rep.limitations.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) }
                    Spacer(Modifier.height(24.dp))
                }
            }
        }
    }
}

@Composable
fun EvalTable(title: String, byH: Map<String, EvalStats>, horizons: List<Int>) {
    Card(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
        Column(Modifier.padding(10.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold)
            Row { listOf("h", "n", "mean", "median", "hit>0").forEach { Text(it, Modifier.weight(1f), style = MaterialTheme.typography.labelSmall) } }
            HorizontalDivider()
            horizons.forEach { h ->
                val s = byH[h.toString()] ?: EvalStats()
                Row {
                    Text("${h}d", Modifier.weight(1f)); Text(s.n.toString(), Modifier.weight(1f))
                    Text(Fmt.pct(s.mean), Modifier.weight(1f), color = changeColor(s.mean))
                    Text(Fmt.pct(s.median), Modifier.weight(1f), color = changeColor(s.median))
                    Text(s.hitRate?.let { Fmt.pct(it, 0).removePrefix("+") } ?: Fmt.NA, Modifier.weight(1f))
                }
            }
        }
    }
}

// ------------------------------------------------------------------------------------------------ detail
@Composable
fun DetailScreen(vm: AppViewModel) {
    val d by vm.detail.collectAsState()
    val wl by vm.watchlist.collectAsState()
    val st = d ?: return
    BackHandler { vm.closeDetail() }
    val watched = wl.data?.any { it.symbol == st.symbol } == true
    Scaffold(topBar = {
        TopAppBar(title = { Text(st.symbol, fontFamily = FontFamily.Monospace) },
            navigationIcon = { IconButton(onClick = { vm.closeDetail() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
            actions = {
                TextButton(onClick = { if (watched) vm.removeWatch(st.symbol) else vm.addWatch(st.symbol) }) {
                    Text(if (watched) "★ Watching" else "☆ Watch")
                }
            })
    }) { pad ->
        Column(Modifier.padding(pad).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 12.dp)) {
            val meta = st.bars.data?.meta
            Text(meta?.name ?: "", style = MaterialTheme.typography.bodyMedium)
            if (meta?.active == 0) Text("Archived / delisted symbol", color = MaterialTheme.colorScheme.error)
            Row(Modifier.padding(vertical = 6.dp)) {
                FilterChip(st.timeframe == "1Day", { vm.setDetailTimeframe("1Day") }, { Text("Daily") })
                Spacer(Modifier.width(6.dp))
                FilterChip(st.timeframe == "5Min", { vm.setDetailTimeframe("5Min") }, { Text("5-min") })
            }
            if (StateBox(!st.bars.data?.bars.isNullOrEmpty(), st.bars.loading, st.bars.error, st.bars.offline,
                    "No ${if (st.timeframe == "1Day") "daily" else "5-min"} bars for this symbol.") { vm.setDetailTimeframe(st.timeframe) }) {
                val bars = st.bars.data!!.bars
                CandleChart(bars)
                val last = bars.last()
                Text("Last bar ${if (st.timeframe == "1Day") last.sessionDate ?: "" else Fmt.bothZones(last.ts, NZ)} · " +
                        "O ${Fmt.num(last.open)} H ${Fmt.num(last.high)} L ${Fmt.num(last.low)} C ${Fmt.num(last.close)} · " +
                        "Vol ${Fmt.compact(last.volume.toDouble())} · ${last.feed.uppercase()} delayed",
                    style = MaterialTheme.typography.labelSmall)
            }
            val r = st.row
            if (r == null) {
                Text("Scanner metrics appear here when this stock is in the latest daily ranking or intraday top 10.",
                    style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(top = 8.dp))
            } else {
                val m = r.metrics
                SectionTitle("Scanner metrics")
                MetricLine("Price", Fmt.num(r.price))
                MetricLine("Change (day)", Fmt.pct(r.changePct), changeColor(r.changePct))
                MetricLine("Relative volume (RVOL, 20 sessions)", Fmt.ratio(r.rvol))
                MetricLine("Volume / avg20", "${Fmt.compact(r.volume?.toDouble())} / ${Fmt.compact(r.avg20Volume)}")
                MetricLine("Buy/sell pressure (est.)", Fmt.num(m.closeLocation),
                    hint = "Estimate from where the close sits in the bar's range (−1 low … +1 high). Not trade-side volume.")
                MetricLine("CMF 20", Fmt.num(m.cmf20)); MetricLine("MFI 14", Fmt.num(m.mfi14, 1))
                if (m.rvolSlot != null || m.vwap != null) {
                    SectionTitle("Intraday (5-min)")
                    MetricLine("Slot RVOL (time-of-day)", Fmt.ratio(m.rvolSlot))
                    MetricLine("Volume spike", Fmt.ratio(m.spike))
                    MetricLine("Momentum 15 min", Fmt.pct(m.momentum15m), changeColor(m.momentum15m))
                    MetricLine("VWAP / price vs VWAP", "${Fmt.num(m.vwap)} / ${Fmt.pct(m.priceVsVwap)}")
                    MetricLine("A/D (session)", Fmt.compact(m.adSession))
                }
                m.signals?.let { SignalsSection(it) }
                m.score?.let { sc ->
                    SectionTitle("Composite score ${Fmt.num(sc.score, 1)} / 100 (${sc.direction ?: Fmt.NA})")
                    Text("How the score is built (points per component; — = data unavailable). Coverage ${Fmt.pct(sc.coverage, 0).removePrefix("+")}. " +
                            "This is a ranking, not a probability.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    sc.components.forEach { (k, v) -> MetricLine(k.replace('_', ' '), Fmt.num(v, 1)) }
                }
            }
            if (st.alerts.isNotEmpty()) {
                SectionTitle("Recent alerts")
                st.alerts.forEach { a -> Text("${Fmt.bothZones(a.createdAt, NZ)} · ${a.kind.replace('_', ' ')} · score ${Fmt.num(a.score)}",
                    style = MaterialTheme.typography.bodySmall) }
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
fun SignalsSection(s: Signals) {
    SectionTitle("Signals (daily)")
    MetricLine("Gap", Fmt.pct(s.gapPct), changeColor(s.gapPct))
    MetricLine("Unusual volume (z-score)", Fmt.num(s.volumeZ))
    MetricLine("Volume acceleration (3d / 20d)", Fmt.ratio(s.volumeAcceleration))
    MetricLine("Price acceleration (ROC5 change)", Fmt.pct(s.priceAcceleration), changeColor(s.priceAcceleration))
    MetricLine("ROC 5 sessions", Fmt.pct(s.roc5), changeColor(s.roc5))
    MetricLine("Trend vs SMA20", Fmt.pct(s.trendVsSma20), changeColor(s.trendVsSma20))
    MetricLine("Breakout (20-session high / low)", when { s.breakoutUp == true -> "up"; s.breakoutDown == true -> "down"
        s.breakoutUp == null -> Fmt.NA; else -> "no" })
    MetricLine("Consolidation before today (range/ATR)", "${Fmt.num(s.consolidationRangeAtr)} ${if (s.consolidating == true) "(tight)" else ""}")
    MetricLine("Volatility ATR14", Fmt.pct(s.atr14Pct).removePrefix("+"))
    MetricLine("Liquidity (avg20 $ volume)", Fmt.compact(s.avg20DollarVolume))
}

// ------------------------------------------------------------------------------------------------ dialogs
@Composable
fun SettingsDialog(vm: AppViewModel, onClose: () -> Unit) {
    val theme by vm.theme.collectAsState()
    val minutes by vm.refreshMinutes.collectAsState()
    AlertDialog(onDismissRequest = onClose, confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
        title = { Text("Settings") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text("Theme", fontWeight = FontWeight.SemiBold)
                listOf("system" to "Follow phone", "light" to "Light", "dark" to "Dark").forEach { (k, label) ->
                    Row(Modifier.fillMaxWidth().clickable { vm.setTheme(k) }, verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(theme == k, { vm.setTheme(k) }); Text(label)
                    }
                }
                Text("Auto-refresh while open", fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(top = 8.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(0, 1, 2, 5, 15).forEach { m ->
                        FilterChip(minutes == m, { vm.setRefreshMinutes(m) }, { Text(if (m == 0) "Off" else "$m min") })
                    }
                }
                Text("Only the visible tab and the market status refresh, and only while the app is on screen.",
                    style = MaterialTheme.typography.labelSmall)
                HorizontalDivider(Modifier.padding(vertical = 8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.Info, null); Spacer(Modifier.width(6.dp))
                    Text("Version ${BuildConfig.VERSION_NAME} · ${vm.backendUrl()}", style = MaterialTheme.typography.labelSmall)
                }
                Text("Market data: delayed SIP (≥20 min), not realtime. Personal analysis only; no trading.",
                    style = MaterialTheme.typography.labelSmall)
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = { onClose(); vm.logout() }, modifier = Modifier.fillMaxWidth()) { Text("Sign out (removes the token from this phone)") }
            }
        })
}

@Composable
fun SearchDialog(vm: AppViewModel, onClose: () -> Unit) {
    var q by remember { mutableStateOf("") }
    val res by vm.searchResults.collectAsState()
    AlertDialog(onDismissRequest = onClose, confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
        title = { Text("Search") },
        text = {
            Column {
                OutlinedTextField(q, { q = it; vm.search(it) }, singleLine = true, label = { Text("Symbol or company name") },
                    modifier = Modifier.fillMaxWidth())
                Box(Modifier.height(320.dp)) {
                    LazyColumn {
                        if (res.loading) item { Text("Searching…", Modifier.padding(8.dp)) }
                        res.error?.let { e -> item { Text(e, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(8.dp)) } }
                        items(res.data.orEmpty(), key = { it.symbol }) { s ->
                            Column(Modifier.fillMaxWidth().clickable { onClose(); vm.openDetail(s.symbol) }.padding(vertical = 6.dp)) {
                                Text(s.symbol + if (s.active == 0) "  (archived)" else "", fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace)
                                Text(s.name ?: "", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                            }
                            HorizontalDivider()
                        }
                    }
                }
            }
        })
}
