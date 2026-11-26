@file:OptIn(ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.BuildConfig
import nz.nst.nasdaqscanner.core.EvalStats
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.RefreshPolicy
import nz.nst.nasdaqscanner.core.ReleaseNotes
import java.time.Year

@Composable
private fun Group(title: String, content: @Composable () -> Unit) = SectionCard(title) { content() }

@Composable
private fun SwitchRow(label: String, hint: String?, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().clickable { onChange(!checked) }.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(label)
            if (hint != null) Text(hint, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}

@Composable
private fun LinkRow(label: String, value: String = "›", onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 8.dp)) {
        Text(label, modifier = Modifier.weight(1f)); Text(value, color = MaterialTheme.colorScheme.primary)
    }
}

@Composable
fun SettingsScreen(vm: AppViewModel) {
    val theme by vm.theme.collectAsState()
    val auto by vm.autoRefresh.collectAsState()
    val secs by vm.refreshSeconds.collectAsState()
    val flashOn by vm.flashEnabled.collectAsState()
    val flashMs by vm.flashMs.collectAsState()
    val reduce by vm.reduceMotion.collectAsState()
    val conn by vm.connection.collectAsState()
    val lastOk by vm.lastSuccess.collectAsState()
    val lastTry by vm.lastAttempt.collectAsState()
    val market by vm.market.collectAsState()
    LazyColumn(Modifier.fillMaxSize()) {
        item {
            Group("Appearance") {
                Text("Theme", fontWeight = FontWeight.SemiBold)
                listOf("dark" to "Dark (default)", "light" to "Light", "system" to "Follow phone").forEach { (k, label) ->
                    Row(Modifier.fillMaxWidth().clickable { vm.setTheme(k) }, verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(theme == k, { vm.setTheme(k) }); Text(label)
                    }
                }
                HorizontalDivider(Modifier.padding(vertical = 6.dp))
                SwitchRow("Smart Value Flash", "Changed values flash blue (up) or red (down). Direction only, not good/bad.", flashOn) { vm.setFlashEnabled(it) }
                Text("Flash duration", style = MaterialTheme.typography.labelMedium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(300, 600, 1000).forEach { ms -> FilterChip(flashMs == ms, { vm.setFlashMs(ms) }, { Text("$ms ms") }) }
                }
                SwitchRow("Reduce motion", "Turns off flashes and decorative animation.", reduce) { vm.setReduceMotion(it) }
            }
        }
        item {
            Group("Data & refresh") {
                SwitchRow("Auto refresh", "Only while the app is open; reads results the server already computed.", auto) { vm.setAutoRefresh(it) }
                Text("Interval (min 15 s to protect the server)", style = MaterialTheme.typography.labelMedium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    RefreshPolicy.CHOICES.forEach { s -> FilterChip(secs == s, { vm.setRefreshSeconds(s) },
                        { Text(if (s < 60) "${s}s" else "${s / 60} min") }) }
                }
                Text("Auto refresh every 30 s does NOT make the data realtime: it is delayed SIP (≥20 min).",
                    style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
                MetricLine("Last refresh attempt", agoText(lastTry))
                MetricLine("Last successful refresh", agoText(lastOk))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { vm.refreshNow() }) { Text("Refresh now") }
                    OutlinedButton(onClick = { vm.clearCache() }) { Text("Clear cache") }
                }
            }
        }
        item {
            Group("Monitoring & alerts") {
                Text("Background monitoring, emergency alerts, sound/vibration, thresholds, cooldown and quiet hours " +
                        "come in Release C. Alerts are currently created by the server and shown in the Alerts tab while the app is open.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        item {
            Group("Connection & security") {
                MetricLine("Backend", vm.backendUrl())
                Row(verticalAlignment = Alignment.CenterVertically) {
                    ConnectionDot(conn); Spacer(Modifier.width(6.dp)); Text(connectionLabel(conn))
                }
                MetricLine("Access token", "stored encrypted (Android Keystore)")
                Text("The token is only ever sent to the built-in HTTPS backend above.", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { vm.testConnection() }) { Text("Test connection") }
                    OutlinedButton(onClick = { vm.logout() }) { Text("Sign out") }
                }
            }
        }
        item {
            Group("Application") {
                MetricLine("App version", "${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})")
                MetricLine("Backend version", market.data?.version ?: Fmt.NA)
                MetricLine("Updates", "Release C (check for updates)")
                LinkRow("Release notes") { vm.open(Route.ReleaseNotes) }
                LinkRow("Backtesting (signal performance & strategy)") { vm.open(Route.Backtest) }
                LinkRow("Signal analytics (weekly evaluation)") { vm.open(Route.Analytics) }
                LinkRow("About NASDAQ Scanner") { vm.open(Route.About) }
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

@Composable
fun AboutScreen(vm: AppViewModel) {
    val market by vm.market.collectAsState()
    val year = maxOf(2026, Year.now().value)
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        BrandLogo(96)
        Spacer(Modifier.height(12.dp))
        Text("NASDAQ Scanner", style = MaterialTheme.typography.headlineMedium)
        Text("Intelligent Market Analysis", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary)
        Spacer(Modifier.height(10.dp))
        Text("Designed & Developed by", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text("Johnny_Vu", style = MaterialTheme.typography.titleLarge)
        Text("© $year Johnny_Vu", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(12.dp))
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(12.dp)) {
                MetricLine("Android app", "${BuildConfig.VERSION_NAME}")
                MetricLine("Build", "#${BuildConfig.BUILD_NUMBER} · ${BuildConfig.GIT_SHA} · ${BuildConfig.BUILD_DATE}")
                MetricLine("Backend", market.data?.version ?: Fmt.NA)
                MetricLine("Market data", "Alpaca · SIP delayed (≥20 min)")
                MetricLine("Infrastructure", "Oracle Cloud (Always Free)")
                MetricLine("Technology", "Kotlin · Jetpack Compose · Python · FastAPI · SQLite")
            }
        }
        AboutBlock("Main features", "Daily ranking with an explainable score · intraday top 10 · RVOL, volume spike, " +
                "buy/sell pressure estimate, momentum, CMF, MFI, A/D, breakout, gap · charts · watchlist · alerts · historical signal analysis.")
        AboutBlock("Data limitations", "Market data is delayed SIP, never realtime. Buy/sell pressure is an estimate from OHLC bars, " +
                "not trade-side volume. Missing data is shown as —, never as 0.")
        AboutBlock("Privacy", "The app talks only to your own NASDAQ Scanner server over HTTPS. Your access token is encrypted " +
                "on this phone with Android Keystore and is never backed up or shared. No analytics or trackers.")
        AboutBlock("Disclaimer", "For personal research and education only. Not financial advice. Past results do not guarantee future " +
                "returns. The app does not place trades.")
        Spacer(Modifier.height(8.dp))
        OutlinedButton(onClick = { vm.open(Route.ReleaseNotes) }) { Text("Release notes") }
        Spacer(Modifier.height(24.dp))
    }
}

@Composable
private fun AboutBlock(title: String, text: String) {
    Column(Modifier.fillMaxWidth().padding(top = 12.dp)) {
        Text(title, style = MaterialTheme.typography.titleSmall)
        Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun ReleaseNotesScreen() {
    LazyColumn(Modifier.fillMaxSize()) {
        ReleaseNotes.ALL.forEach { e ->
            item {
                SectionCard("Version ${e.version} · ${e.date}") {
                    e.items.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall, modifier = Modifier.padding(vertical = 2.dp)) }
                }
            }
        }
    }
}

@Composable
fun AnalyticsScreen(vm: AppViewModel) {
    val st by vm.evaluation.collectAsState()
    val rep = st.data?.report
    LazyColumn(Modifier.fillMaxSize().padding(horizontal = 2.dp)) {
        item {
            Column(Modifier.padding(12.dp)) {
                Text("Historical signal analysis", style = MaterialTheme.typography.titleMedium)
                Text("Point-in-time evaluation of the daily rules: entry = next session open, exit = close after h sessions. " +
                        "Past results only, before costs. Not a prediction or a trading recommendation.",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        item {
            StateBox(rep != null && rep.error == null, st.loading, st.error ?: rep?.error, st.offline,
                st.data?.note ?: "No evaluation yet (recomputed weekly after the daily scan).") { vm.refreshEvaluation() }
        }
        if (rep != null && rep.error == null) {
            item {
                Text("Signals ${rep.signalRange?.start} → ${rep.signalRange?.end} (${rep.signalRange?.sessions} sessions) · " +
                        "${rep.symbolsScanned} symbols · updated ${Fmt.bothZones(rep.generatedAt, NZ)}",
                    style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(horizontal = 12.dp))
            }
            listOf("all" to "Candidates (all)", "up" to "Candidates, up-move", "down" to "Candidates, down-move").forEach { (k, label) ->
                rep.candidates[k]?.let { byH -> item { EvalTable(label, byH, rep.horizonsSessions) } }
            }
            item { EvalTable("Baseline: all eligible stocks", rep.baselineEligible, rep.horizonsSessions) }
            rep.scoreBuckets.forEach { (band, byH) -> item { EvalTable("Composite score $band", byH, rep.horizonsSessions) } }
            item {
                SectionCard("Limitations") { rep.limitations.forEach { Text("• $it", style = MaterialTheme.typography.bodySmall) } }
                Spacer(Modifier.height(24.dp))
            }
        }
    }
}

@Composable
fun EvalTable(title: String, byH: Map<String, EvalStats>, horizons: List<Int>) {
    SectionCard(title) {
        Row { listOf("h", "n", "mean", "median", "hit>0").forEach {
            Text(it, Modifier.weight(1f), style = MaterialTheme.typography.labelSmall, textAlign = TextAlign.End) } }
        HorizontalDivider()
        horizons.forEach { h ->
            val s = byH[h.toString()] ?: EvalStats()
            Row {
                Text("${h}d", Modifier.weight(1f), textAlign = TextAlign.End)
                Text(s.n.toString(), Modifier.weight(1f), textAlign = TextAlign.End)
                Text(arrowPct(s.mean), Modifier.weight(1f), color = changeColor(s.mean), textAlign = TextAlign.End)
                Text(arrowPct(s.median), Modifier.weight(1f), color = changeColor(s.median), textAlign = TextAlign.End)
                Text(s.hitRate?.let { Fmt.pct(it, 0).removePrefix("+") } ?: Fmt.NA, Modifier.weight(1f), textAlign = TextAlign.End)
            }
        }
    }
}
