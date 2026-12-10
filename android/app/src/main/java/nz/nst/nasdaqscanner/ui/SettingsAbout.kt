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
import androidx.compose.material3.Button
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.TextButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Switch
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
import nz.nst.nasdaqscanner.core.Severity
import nz.nst.nasdaqscanner.core.Versions
import nz.nst.nasdaqscanner.core.AlertSettings
import nz.nst.nasdaqscanner.monitor.AlertMonitor
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import android.content.Intent
import android.os.Build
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
    AdaptiveRow(Modifier.clickable(onClick = onClick).padding(vertical = 8.dp), start = { Text(label) }) {
        Text(value, color = MaterialTheme.colorScheme.primary)
    }
}

@Composable
fun SettingsScreen(vm: AppViewModel) {
    val theme by vm.theme.collectAsState()
    val lang by vm.language.collectAsState()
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
                Text("Language / Ngôn ngữ", fontWeight = FontWeight.SemiBold)
                nz.nst.nasdaqscanner.core.I18n.LANGUAGES.forEach { (k, label) ->
                    Row(Modifier.fillMaxWidth().clickable { vm.setLanguage(k) }, verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(lang == k, { vm.setLanguage(k) }); Text(label)
                    }
                }
                HorizontalDivider(Modifier.padding(vertical = 6.dp))
                Text("Theme", fontWeight = FontWeight.SemiBold)
                listOf("dark" to "Dark (default)", "light" to "Light", "system" to "Follow phone").forEach { (k, label) ->
                    Row(Modifier.fillMaxWidth().clickable { vm.setTheme(k) }, verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(theme == k, { vm.setTheme(k) }); Text(label)
                    }
                }
                HorizontalDivider(Modifier.padding(vertical = 6.dp))
                SwitchRow("Smart Value Flash", "Changed values flash green (up) or red (down). Direction only, not good/bad.", flashOn) { vm.setFlashEnabled(it) }
                Text("Flash duration", style = MaterialTheme.typography.labelMedium)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf(300, 600, 1000).forEach { ms -> FilterChip(flashMs == ms, { vm.setFlashMs(ms) }, { Text("$ms ms") }) }
                }
                SwitchRow("Reduce motion", "Turns off flashes and decorative animation.", reduce) { vm.setReduceMotion(it) }
                val mq by vm.marquee.collectAsState()
                SwitchRow("Scrolling title bar", "The top banner text scrolls; turn off for a still banner.", mq) { vm.setMarquee(it) }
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
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { vm.refreshNow() }) { Text("Refresh now") }
                    OutlinedButton(onClick = { vm.clearCache() }) { Text("Clear cache") }
                }
            }
        }
        item { MonitoringGroup(vm) }
        item {
            Group("Connection & security") {
                MetricLine("Backend", vm.backendUrl())
                Row(verticalAlignment = Alignment.CenterVertically) {
                    ConnectionDot(conn); Spacer(Modifier.width(6.dp)); Text(connectionLabel(conn))
                }
                MetricLine("Access token", "stored encrypted (Android Keystore)")
                Text("The token is only ever sent to the built-in HTTPS backend above.", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { vm.testConnection() }) { Text("Test connection") }
                    OutlinedButton(onClick = { vm.logout() }) { Text("Sign out") }
                }
            }
        }
        item { WebAccountsGroup(vm) }
        item {
            Group("Application") {
                MetricLine("App version", "${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})")
                MetricLine("Backend version", market.data?.version ?: Fmt.NA)
                UpdateStatus(vm)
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
                UpdateStatus(vm)
                MetricLine("Market data", "Alpaca · SIP delayed (≥20 min)")
                MetricLine("Infrastructure", "Oracle Cloud (Always Free)")
                MetricLine("Technology", "Kotlin · Jetpack Compose · Python · FastAPI · SQLite")
            }
        }
        SystemStatusBlock(vm)
        AboutBlock("Signal definitions", "Research states (experimental): Early watch, Setup forming, Bullish setup, Trend " +
                "continuation, Chase risk, Failed setup, Exit watch, Bearish setup, Avoid, Insufficient data. Each state lists " +
                "its supporting and contradicting reasons, risks and an invalidation rule. Formulas: docs/FORMULAS.md.")
        AboutBlock("Score methodology", "Composite score 0–100 = sum of documented components (RVOL, unusual volume, move, " +
                "close location, breakout, volume acceleration, money flow, liquidity). Experimental bullish / bearish / risk " +
                "scores are separate heuristics. None of them is a probability of success, and none has been validated yet.")
        AboutBlock("Backtest limitations", "About one year of daily history, one market regime, raw (unadjusted) prices, " +
                "survivorship bias for stocks delisted before collection, assumed costs and spreads. Labels: INSUFFICIENT " +
                "EVIDENCE / NOT VALIDATED until statistically supported out of sample.")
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


private fun hhmm(min: Int) = "%02d:%02d".format(min / 60, min % 60)

/** Settings → Monitoring & alerts (Release C). Everything is local to the phone; the server's alert rules are unchanged. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MonitoringGroup(vm: AppViewModel) {
    val s by vm.alertSettings.collectAsState()
    val status by vm.monitorStatus.collectAsState()
    val ctx = LocalContext.current
    LaunchedEffect(Unit) { vm.refreshMonitorStatus() }
    val askPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        vm.updateAlertSettings { it.copy(notificationsEnabled = granted) }
    }
    Group("Monitoring & alerts") {
        SwitchRow("Alert notifications",
            "Checks the server about every 15 min in the background (Android may delay it to save battery). " +
                "Not realtime push: data is delayed SIP.", s.notificationsEnabled) { on ->
            if (on && Build.VERSION.SDK_INT >= 33 && !AlertMonitor.canNotify(ctx)) askPermission.launch(android.Manifest.permission.POST_NOTIFICATIONS)
            else vm.updateAlertSettings { it.copy(notificationsEnabled = on) }
        }
        if (s.notificationsEnabled && !AlertMonitor.canNotify(ctx)) Text("Notifications are blocked in Android settings for this app.",
            color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.labelSmall)
        Text("Notify from severity", style = MaterialTheme.typography.labelMedium)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Severity.entries.forEach { sv -> FilterChip(s.minSeverity == sv, { vm.updateAlertSettings { it.copy(minSeverity = sv) } }, { Text(sv.label) }) }
        }
        Text("Info = daily candidates · Warning = unusual intraday volume · Critical = slot RVOL ≥ 8 or spike ≥ 6",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text("Minimum slot RVOL (intraday)", style = MaterialTheme.typography.labelMedium)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            AlertSettings.RVOL_CHOICES.forEach { r -> FilterChip(s.minRvolSlot == r, { vm.updateAlertSettings { it.copy(minRvolSlot = r) } },
                { Text(if (r == 0.0) "Server rule" else "≥ ${r.toInt()}×") }) }
        }
        SwitchRow("Watchlist only", "Only notify for stocks in your watchlist.", s.watchlistOnly) { on -> vm.updateAlertSettings { it.copy(watchlistOnly = on) } }
        SwitchRow("Daily candidate summary", "Also notify end-of-day candidates (severity Info).", s.includeDaily) { on -> vm.updateAlertSettings { it.copy(includeDaily = on) } }
        Text("Cooldown per stock", style = MaterialTheme.typography.labelMedium)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            AlertSettings.COOLDOWN_CHOICES.forEach { m -> FilterChip(s.cooldownMinutes == m, { vm.updateAlertSettings { it.copy(cooldownMinutes = m) } },
                { Text(if (m == 0) "Off" else "$m min") }) }
        }
        HorizontalDivider(Modifier.padding(vertical = 6.dp))
        SwitchRow("Quiet hours (NZ time)", "${hhmm(s.quietStartMinutes)} – ${hhmm(s.quietEndMinutes)}: no notifications.", s.quietEnabled) { on ->
            vm.updateAlertSettings { it.copy(quietEnabled = on) } }
        if (s.quietEnabled) {
            Text("Start", style = MaterialTheme.typography.labelMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(20, 21, 22, 23, 0).forEach { h -> FilterChip(s.quietStartMinutes == h * 60, { vm.updateAlertSettings { it.copy(quietStartMinutes = h * 60) } }, { Text(hhmm(h * 60)) }) }
            }
            Text("End", style = MaterialTheme.typography.labelMedium)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(5, 6, 7, 8, 9).forEach { h -> FilterChip(s.quietEndMinutes == h * 60, { vm.updateAlertSettings { it.copy(quietEndMinutes = h * 60) } }, { Text(hhmm(h * 60)) }) }
            }
            SwitchRow("Critical alerts bypass quiet hours", "The US session runs overnight in New Zealand.", s.criticalBypassesQuiet) { on ->
                vm.updateAlertSettings { it.copy(criticalBypassesQuiet = on) } }
        }
        HorizontalDivider(Modifier.padding(vertical = 6.dp))
        Text("Trade Ideas transitions", style = MaterialTheme.typography.labelLarge)
        Text("Sent only when a state changes (never repeated for an unchanged state). Holding risks are Critical.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        androidx.compose.foundation.layout.FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            nz.nst.nasdaqscanner.core.AlertSettings.IDEA_TYPES.forEach { (k, label) ->
                FilterChip(k in s.ideaTypes, { vm.updateAlertSettings { st -> st.copy(ideaTypes = if (k in st.ideaTypes) st.ideaTypes - k else st.ideaTypes + k) } },
                    { Text(label, maxLines = 1, softWrap = false) })
            }
        }
        SwitchRow("Include experimental (unvalidated) ideas", "Off = only validated decisions notify. Each notification says which it is.",
            s.ideaExperimental) { on -> vm.updateAlertSettings { it.copy(ideaExperimental = on) } }
        HorizontalDivider(Modifier.padding(vertical = 6.dp))
        SwitchRow("Sound", null, s.sound) { on -> vm.updateAlertSettings { it.copy(sound = on) } }
        SwitchRow("Vibration", null, s.vibrate) { on -> vm.updateAlertSettings { it.copy(vibrate = on) } }
        val testRes by vm.testNotifyResult.collectAsState()
        val askForTest = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) vm.sendTestNotification(false)
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = {
                if (Build.VERSION.SDK_INT >= 33 && !AlertMonitor.canNotify(ctx)) askForTest.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                else vm.sendTestNotification(false)
            }) { Text("Test notification") }
            OutlinedButton(onClick = { vm.sendTestNotification(true) }) { Text("Test critical alert") }
        }
        Text("Sends one sample notification with the sound / vibration chosen above. Phone silent or Do Not Disturb mode can still mute it.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        testRes?.let { Text(it, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary) }
        MetricLine("Last background check", status)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { vm.checkAlertsNow() }, enabled = s.notificationsEnabled) { Text("Check now") }
            OutlinedButton(onClick = {
                ctx.startActivity(Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                    .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, ctx.packageName))
            }) { Text("Android channels") }
        }
        Text("Without Firebase or any paid push service. For alerts within minutes keep the app open during the US session.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/**
 * "Update now" (0.9.5): downloads the signed APK inside the app, verifies its SHA-256 and signing key, then opens
 * Android's installer (it shows "Update"; data and sign-in are kept). The browser link stays as a fallback.
 */
@Composable
fun UpdateActions(vm: AppViewModel, rel: nz.nst.nasdaqscanner.core.AndroidRelease) {
    val uri = LocalUriHandler.current
    val inst by vm.install.collectAsState()
    val busy = inst?.startsWith("downloading") == true
    Button(onClick = { vm.downloadAndInstall(rel) }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
        Text(when {
            busy -> "Downloading… " + inst!!.substringAfter(':') + "%"
            inst == "installing" -> "Install again " + rel.latestVersion
            else -> "Update now to " + rel.latestVersion
        })
    }
    when {
        inst == "permission" -> Text("Allow \"Install unknown apps\" for NASDAQ Scanner in the screen that opened, then come back and tap Update now again.",
            style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
        inst == "installing" -> Text("Android's installer is open: tap Update. Your data and sign-in are kept.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        inst?.startsWith("error:") == true -> Text("Update failed: " + inst!!.removePrefix("error:") + ". Use Download in browser instead.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
    }
    val apk = Versions.apkUrl(rel)
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        if (apk != null) TextButton(onClick = { uri.openUri(apk) }) { Text("Download in browser") }
        TextButton(onClick = { uri.openUri(rel.releaseUrl) }) { Text("Open release page") }
    }
}

/** Update check against the backend's release metadata (no GitHub token in the app; only this repo's release links). */
@Composable
fun UpdateStatus(vm: AppViewModel) {
    val st by vm.appLatest.collectAsState()
    val uri = LocalUriHandler.current
    val rel = st.data?.android
    val status = Versions.status(BuildConfig.VERSION_NAME, rel)
    val chk by vm.updateCheck.collectAsState()
    val text = when {
        chk == "checking" || (st.loading && st.data == null) -> "Checking…"
        chk?.startsWith("error") == true -> "Could not check (${chk!!.removePrefix("error: ")})"
        st.error != null && st.data == null -> "Could not check (${st.error})"
        status == Versions.Status.UPDATE_REQUIRED -> "Update required: ${rel?.latestVersion}"
        status == Versions.Status.UPDATE_AVAILABLE -> "Update available: ${rel?.latestVersion}"
        status == Versions.Status.UP_TO_DATE -> "Up to date (latest ${rel?.latestVersion})"
        else -> "Unknown"
    }
    val color = when (status) {
        Versions.Status.UPDATE_REQUIRED -> MaterialTheme.colorScheme.error
        Versions.Status.UPDATE_AVAILABLE -> LocalMarketColors.current.warn
        else -> MaterialTheme.colorScheme.onSurface
    }
    MetricLine("Updates", text, color)
    if (rel != null && (status == Versions.Status.UPDATE_AVAILABLE || status == Versions.Status.UPDATE_REQUIRED)) {
        // The action comes first and is unmistakable; the notes follow (owner feedback 2026-12-06: no visible update button).
        UpdateActions(vm, rel)
        rel.notes.take(3).forEach { Text("• $it", style = MaterialTheme.typography.labelSmall) }
    }
    if (st.updatedAt != null && chk != "checking") Text("This app: ${BuildConfig.VERSION_NAME} · last checked " +
        java.time.format.DateTimeFormatter.ofPattern("HH:mm:ss").withZone(NZ).format(st.updatedAt),
        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    OutlinedButton(onClick = { vm.checkForUpdatesNow() }, enabled = chk != "checking") {
        Text(if (chk == "checking") "Checking…" else "Check for updates") }
}


@Composable
private fun SystemStatusBlock(vm: AppViewModel) {
    val st by vm.status.collectAsState()
    val market by vm.market.collectAsState()
    val ranking by vm.ranking.collectAsState()
    Column(Modifier.fillMaxWidth().padding(top = 12.dp)) {
        Text("System status", style = MaterialTheme.typography.titleSmall)
        val d = st.data
        MetricLine("Server health", when (d?.integrityOk) { true -> "OK (database integrity checked)"; false -> "PROBLEM"; null -> Fmt.NA })
        MetricLine("Backend version", d?.version ?: market.data?.version ?: Fmt.NA)
        MetricLine("Data source / delay", "Alpaca SIP, delayed ≥${market.data?.data?.feedDelayMinutes ?: 20} min (not realtime)")
        MetricLine("Last successful daily scan", Fmt.bothZones(ranking.data?.run?.finishedAt ?: d?.workers?.get("daily")?.lastRun?.finishedAt, NZ))
        MetricLine("Last intraday run", Fmt.bothZones(d?.workers?.get("intraday")?.lastRun?.finishedAt, NZ))
        MetricLine("Last backtest", Fmt.bothZones(d?.workers?.get("backtest")?.lastRun?.startedAt, NZ))
        MetricLine("Last backup", Fmt.bothZones(d?.lastBackup?.createdAt, NZ) +
                (if (d?.lastBackup?.uploaded == 1) " · off-site copy OK" else ""))
        if (st.error != null) Text(st.error!!, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
    }
}
