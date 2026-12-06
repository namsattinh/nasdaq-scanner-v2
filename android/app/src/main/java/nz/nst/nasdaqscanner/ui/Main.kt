@file:OptIn(ExperimentalMaterial3Api::class)

package nz.nst.nasdaqscanner.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.basicMarquee
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.AccountBox
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.ThumbUp
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import java.time.Duration
import java.time.Instant

@Composable
fun AppRoot(vm: AppViewModel) {
    val loggedIn by vm.loggedIn.collectAsState()
    val flashEvent by vm.flash.collectAsState()
    val flashOn by vm.flashEnabled.collectAsState()
    val flashMs by vm.flashMs.collectAsState()
    val reduce by vm.reduceMotion.collectAsState()
    androidx.compose.runtime.CompositionLocalProvider(LocalFlash provides FlashConfig(flashEvent, flashOn && !reduce, flashMs)) {
        if (!loggedIn) LoginScreen(vm) else { MainScreen(vm); UpdatePrompt(vm) }
    }
}

/** Shown once per new version after the start-up check: update from inside the app, or later (Settings → Updates). */
@Composable
fun UpdatePrompt(vm: AppViewModel) {
    val st by vm.appLatest.collectAsState()
    val dismissed by vm.updatePromptDismissed.collectAsState()
    val inst by vm.install.collectAsState()
    val rel = st.data?.android ?: return
    val status = nz.nst.nasdaqscanner.core.Versions.status(nz.nst.nasdaqscanner.BuildConfig.VERSION_NAME, rel)
    val needed = status == nz.nst.nasdaqscanner.core.Versions.Status.UPDATE_AVAILABLE ||
        status == nz.nst.nasdaqscanner.core.Versions.Status.UPDATE_REQUIRED
    if (!needed || dismissed == rel.latestVersion) return
    androidx.compose.material3.AlertDialog(
        onDismissRequest = { if (inst?.startsWith("downloading") != true) vm.dismissUpdatePrompt(rel.latestVersion) },
        title = { Text("Update available: " + rel.latestVersion) },
        text = { Column {
            Text("This app: " + nz.nst.nasdaqscanner.BuildConfig.VERSION_NAME + ". The new version installs over it; data and sign-in are kept.",
                style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
            UpdateActions(vm, rel)
        } },
        confirmButton = {},
        dismissButton = {
            androidx.compose.material3.TextButton(onClick = { vm.dismissUpdatePrompt(rel.latestVersion) }) { Text("Later") }
        })
}

// ------------------------------------------------------------------------------------------------ login
@Composable
fun LoginScreen(vm: AppViewModel) {
    var token by remember { mutableStateOf("") }
    val err by vm.loginError.collectAsState()
    val busy by vm.loginBusy.collectAsState()
    Column(Modifier.fillMaxSize().padding(24.dp).imePadding().verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        BrandLogo(84)
        Spacer(Modifier.height(14.dp))
        Text("NASDAQ Scanner", style = MaterialTheme.typography.headlineMedium)
        Text("Intelligent Market Analysis", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.titleSmall)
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
        Text("Use the same token as the web dashboard. It is verified with the server, then stored encrypted by an " +
                "Android Keystore key. Delayed SIP data, not realtime. No trading.",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text("Server: ${vm.backendUrl()}", style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(top = 4.dp))
    }
}

/** Seconds until the next automatic refresh, ticking once per second (only while the screen is shown). */
@Composable
fun rememberCountdown(vm: AppViewModel): Long? {
    val next by vm.nextRefreshAt.collectAsState()
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { now = System.currentTimeMillis(); delay(1000) } }
    return next?.let { (it.toEpochMilli() - now) / 1000 }
}

// ------------------------------------------------------------------------------------------------ main
@Composable
fun MainScreen(vm: AppViewModel) {
    val tab by vm.tab.collectAsState()
    val routes by vm.routes.collectAsState()
    val market by vm.market.collectAsState()
    val conn by vm.connection.collectAsState()
    val auto by vm.autoRefresh.collectAsState()
    val alertsSt by vm.alerts.collectAsState()
    val read by vm.readState.collectAsState()
    val unread = read.unread(alertsSt.data.orEmpty())
    var showSearch by remember { mutableStateOf(false) }
    val countdown = rememberCountdown(vm)
    BackHandler(enabled = routes.isNotEmpty()) { vm.back() }
    val top = routes.lastOrNull()
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        val bigFont = androidx.compose.ui.platform.LocalDensity.current.fontScale >= 1.5f
                        if (top == null && !bigFont) { BrandLogo(28); Spacer(Modifier.width(8.dp)) }
                        Text(when (top) {
                            is Route.Detail -> top.symbol
                            Route.Analytics -> "Signal Analytics"
                            Route.Backtest -> "Backtesting"
                            Route.About -> "About"
                            Route.ReleaseNotes -> "Release Notes"
                            Route.Settings -> "Settings"
                            null -> tab.title
                        }, fontWeight = FontWeight.SemiBold, maxLines = 1,
                            overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                    }
                },
                navigationIcon = {
                    if (top != null) IconButton(onClick = { vm.back() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
                },
                actions = {
                    IconButton(onClick = { showSearch = true }) { Icon(Icons.Filled.Search, "Search stocks") }
                    IconButton(onClick = { vm.refreshNow() }) { Icon(Icons.Filled.Refresh, "Refresh now") }
                    if (top != Route.Settings) IconButton(onClick = { vm.open(Route.Settings) }) { Icon(Icons.Filled.Settings, "Settings") }
                },
            )
        },
        bottomBar = {
            // Labels only when they fit: with a large font scale or a narrow screen the bar shows icons only
            // (each icon keeps its content description for TalkBack). Font scaling itself is never disabled.
            val cfg = androidx.compose.ui.platform.LocalConfiguration.current
            val showLabels = androidx.compose.ui.platform.LocalDensity.current.fontScale < 1.3f && cfg.screenWidthDp >= 360
            NavigationBar {
                Tab.entries.forEach { t ->
                    NavigationBarItem(selected = tab == t && top == null, onClick = { vm.selectTab(t) },
                        label = if (showLabels) {
                            { Text(t.label, maxLines = 1, softWrap = false, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis) }
                        } else null,
                        alwaysShowLabel = showLabels,
                        icon = {
                            val ic = when (t) {
                                Tab.DASHBOARD -> Icons.Filled.Home; Tab.IDEAS -> Icons.Filled.ThumbUp
                                Tab.SCANNER -> Icons.AutoMirrored.Filled.List; Tab.PORTFOLIO -> Icons.Filled.AccountBox
                                Tab.ALERTS -> Icons.Filled.Notifications }
                            if (t == Tab.ALERTS && unread > 0) BadgedBox(badge = { Badge { Text(if (unread > 99) "99+" else "$unread") } }) { Icon(ic, t.label) }
                            else Icon(ic, t.label)
                        })
                }
            }
        },
    ) { pad ->
        SelectionContainer {
            Column(Modifier.padding(pad).fillMaxSize()) {
            BrandBanner(vm)
            DataStatusBar(market.data, conn, countdown, auto)
            when (top) {
                is Route.Detail -> DetailScreen(vm)
                Route.Analytics -> AnalyticsScreen(vm)
                Route.Backtest -> BacktestScreen(vm)
                Route.About -> AboutScreen(vm)
                Route.ReleaseNotes -> ReleaseNotesScreen()
                Route.Settings -> SettingsScreen(vm)
                null -> when (tab) {
                    Tab.DASHBOARD -> DashboardScreen(vm)
                    Tab.IDEAS -> IdeasScreen(vm)
                    Tab.SCANNER -> ScannerScreen(vm)
                    Tab.PORTFOLIO -> PortfolioScreen(vm)
                    Tab.ALERTS -> AlertsScreen(vm)
                }
            }
            }
        }
    }
    if (showSearch) SearchDialog(vm) { showSearch = false }
}

fun agoText(at: Instant?): String = at?.let { "${Duration.between(it, Instant.now()).seconds.coerceAtLeast(0)} s ago" } ?: "never"


/** Banner: app name, developer, version and year. Scrolls (marquee) unless turned off or Reduce motion is on. */
@OptIn(androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun BrandBanner(vm: AppViewModel) {
    val on by vm.marquee.collectAsState()
    val reduce by vm.reduceMotion.collectAsState()
    val text = "NASDAQ Scanner  ·  Developed by Johnny_Vu  ·  Version ${nz.nst.nasdaqscanner.BuildConfig.VERSION_NAME}  ·  © 2026  ·  " +
        "Research aid — delayed data, not financial advice"
    androidx.compose.material3.Surface(color = MaterialTheme.colorScheme.primaryContainer, modifier = Modifier.fillMaxWidth()) {
        Text(text, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onPrimaryContainer, maxLines = 1,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 3.dp).let {
                if (on && !reduce) it.basicMarquee(iterations = Int.MAX_VALUE) else it })
    }
}
