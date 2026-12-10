package nz.nst.nasdaqscanner.ui

import android.app.Application
import androidx.compose.foundation.lazy.LazyListState
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.builtins.ListSerializer
import nz.nst.nasdaqscanner.BuildConfig
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.AlertSettings
import nz.nst.nasdaqscanner.core.AppLatestResponse
import nz.nst.nasdaqscanner.core.AndroidRelease
import nz.nst.nasdaqscanner.core.AppUpdate
import nz.nst.nasdaqscanner.core.Versions
import nz.nst.nasdaqscanner.update.Installer
import kotlinx.coroutines.async
import nz.nst.nasdaqscanner.core.ReadState
import nz.nst.nasdaqscanner.core.Severity
import nz.nst.nasdaqscanner.monitor.AlertMonitor
import nz.nst.nasdaqscanner.core.ApiResult
import nz.nst.nasdaqscanner.core.BarsResponse
import nz.nst.nasdaqscanner.core.Connection
import nz.nst.nasdaqscanner.core.EvaluationResponse
import nz.nst.nasdaqscanner.core.FilterPreset
import nz.nst.nasdaqscanner.core.FlashTracker
import nz.nst.nasdaqscanner.core.IntradayResponse
import nz.nst.nasdaqscanner.core.MarketResponse
import nz.nst.nasdaqscanner.core.RankingResponse
import nz.nst.nasdaqscanner.core.RefreshPolicy
import nz.nst.nasdaqscanner.core.ResultRow
import nz.nst.nasdaqscanner.core.ScanFilter
import nz.nst.nasdaqscanner.core.ScannerApi
import nz.nst.nasdaqscanner.core.ScannerJson
import nz.nst.nasdaqscanner.core.SymbolMeta
import nz.nst.nasdaqscanner.core.Symbols
import nz.nst.nasdaqscanner.core.WatchItem
import nz.nst.nasdaqscanner.security.Prefs
import nz.nst.nasdaqscanner.security.TokenStore
import java.time.Duration
import java.time.Instant

/** One data section with explicit loading / offline / error state. Old data stays visible while refreshing. */
data class Load<T>(
    val data: T? = null,
    val loading: Boolean = false,
    val error: String? = null,
    val offline: Boolean = false,
    val updatedAt: Instant? = null,
)

/** Short labels so the bottom bar never truncates at large font scales. */
enum class Tab(val label: String, val title: String) {
    DASHBOARD("Home", "NASDAQ Scanner"), IDEAS("Ideas", "Ideas"), SCANNER("Scan", "Scanner"),
    PORTFOLIO("Portfolio", "Portfolio & Watchlist"), ALERTS("Alerts", "Alerts")
}

/** Scanner modes: research-state lists (backend ≥ 0.12.0) plus the original daily ranking and intraday top 10. */
enum class ScannerMode(val label: String, val states: Set<String>?) {
    OPPORTUNITIES("Opportunities", null), EARLY("Early watch", nz.nst.nasdaqscanner.core.States.EARLY),
    BULLISH("Bullish", nz.nst.nasdaqscanner.core.States.BULLISH), BEARISH("Bearish", nz.nst.nasdaqscanner.core.States.BEARISH),
    RISK("Risk", nz.nst.nasdaqscanner.core.States.RISK), DAILY("Daily ranking", null), INTRADAY("Intraday", null);
    val usesSetups: Boolean get() = this != DAILY && this != INTRADAY
}

sealed interface Route {
    data class Detail(val symbol: String) : Route
    data object Analytics : Route
    data object Backtest : Route
    data object About : Route
    data object ReleaseNotes : Route
    data object Settings : Route
}

data class DetailState(
    val symbol: String,
    val row: ResultRow? = null,
    val timeframe: String = "1Day",
    val bars: Load<BarsResponse> = Load(loading = true),
    val alerts: List<Alert> = emptyList(),
    val setup: nz.nst.nasdaqscanner.core.SymbolSetupResponse? = null,
    val idea: nz.nst.nasdaqscanner.core.IdeaDetail? = null,
)

/** Cells that changed in the last refresh: key "D|SYM|metric" (daily) or "I|SYM|metric" (intraday). */
data class FlashEvent(val dirs: Map<String, FlashTracker.Dir> = emptyMap(), val stampMs: Long = 0L)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val tokens = TokenStore(app)
    val prefs = Prefs(app)
    private val api = ScannerApi(BuildConfig.BACKEND_URL, { tokens.get() })
    private val policy = RefreshPolicy(prefs.refreshSeconds)
    private val dailyFlash = FlashTracker()
    private val intradayFlash = FlashTracker()

    private val _loggedIn = MutableStateFlow(tokens.get() != null)
    val loggedIn: StateFlow<Boolean> = _loggedIn.asStateFlow()
    val loginError = MutableStateFlow<String?>(null)
    val loginBusy = MutableStateFlow(false)

    // ---- settings (persisted)
    val theme = MutableStateFlow(prefs.themeMode)
    val language = MutableStateFlow(prefs.language).also { nz.nst.nasdaqscanner.core.I18n.lang = it.value }
    val autoRefresh = MutableStateFlow(prefs.autoRefresh)
    val refreshSeconds = MutableStateFlow(policy.intervalSeconds)
    val flashEnabled = MutableStateFlow(prefs.flashEnabled)
    val flashMs = MutableStateFlow(prefs.flashMs)
    val reduceMotion = MutableStateFlow(prefs.reduceMotion)
    val presets = MutableStateFlow(loadPresets())

    // ---- navigation (state kept while switching tabs)
    val tab = MutableStateFlow(Tab.DASHBOARD)
    val scannerMode = MutableStateFlow(ScannerMode.OPPORTUNITIES)
    val setups = MutableStateFlow(Load<nz.nst.nasdaqscanner.core.SetupsResponse>())
    /** Stock detail: Simple (setup card) or Advanced (all indicators). Persisted. */
    val detailAdvanced = MutableStateFlow(prefs.detailAdvanced)
    /** Alerts list shows important alerts (Warning/Critical) by default; Info (daily candidates) on demand. */
    val alertsImportantOnly = MutableStateFlow(true)
    val routes = MutableStateFlow<List<Route>>(emptyList())
    val dashboardList = LazyListState()
    val dailyList = LazyListState()
    val setupList = LazyListState()
    val intradayList = LazyListState()
    val watchList = LazyListState()
    val alertList = LazyListState()

    // ---- data
    val market = MutableStateFlow(Load<MarketResponse>())
    val ranking = MutableStateFlow(Load<RankingResponse>())
    val intraday = MutableStateFlow(Load<IntradayResponse>())
    val alerts = MutableStateFlow(Load<List<Alert>>())
    val showSuppressed = MutableStateFlow(false)
    val watchlist = MutableStateFlow(Load<List<WatchItem>>())
    val evaluation = MutableStateFlow(Load<EvaluationResponse>())
    val backtest = MutableStateFlow(Load<nz.nst.nasdaqscanner.core.BacktestResponse>())
    val filter = MutableStateFlow(ScanFilter())
    val detail = MutableStateFlow<DetailState?>(null)
    val searchResults = MutableStateFlow(Load<List<SymbolMeta>>())
    val flash = MutableStateFlow(FlashEvent())

    // ---- refresh status
    val connection = MutableStateFlow(Connection.UNKNOWN)
    val lastAttempt = MutableStateFlow<Instant?>(null)
    val lastSuccess = MutableStateFlow<Instant?>(null)
    val nextRefreshAt = MutableStateFlow<Instant?>(null)

    // Alert center + monitoring (Release C)
    val alertSettings = MutableStateFlow(AlertMonitor.loadSettings(prefs))
    val readState = MutableStateFlow(ReadState.decode(prefs.readState))
    val severityFilter = MutableStateFlow<Severity?>(null)
    val unreadOnly = MutableStateFlow(false)
    val monitorStatus = MutableStateFlow(monitorLine())
    val appLatest = MutableStateFlow(Load<AppLatestResponse>())
    private var searchJob: Job? = null
    private var wakeUp: Job? = null

    // ================================================================= auth
    fun login(token: String) {
        val t = token.trim()
        if (t.length < 16) { loginError.value = "The token looks too short. Paste the full dashboard token."; return }
        loginBusy.value = true; loginError.value = null
        viewModelScope.launch {
            when (val r = api.verifyToken(t)) {
                is ApiResult.Success -> {
                    tokens.save(t); _loggedIn.value = true
                    AlertMonitor.sync(getApplication<android.app.Application>(), alertSettings.value, true)
                    market.value = Load(r.value, updatedAt = Instant.now()); markSuccess()
                }
                is ApiResult.Unauthorized -> loginError.value = "Token not accepted by the server."
                is ApiResult.Offline -> loginError.value = "Cannot reach the server. Check your internet connection."
                is ApiResult.Failure -> loginError.value = "Server problem (${r.httpCode ?: "?"}). Try again later."
            }
            loginBusy.value = false
        }
    }

    fun logout(reason: String? = null) {
        tokens.clear(); api.clearCache(); _loggedIn.value = false; loginError.value = reason
        AlertMonitor.sync(getApplication<android.app.Application>(), alertSettings.value, false); prefs.lastNotifiedId = -1L
        market.value = Load(); ranking.value = Load(); intraday.value = Load(); alerts.value = Load()
        watchlist.value = Load(); evaluation.value = Load(); searchResults.value = Load(); backtest.value = Load()
        detail.value = null; routes.value = emptyList(); dailyFlash.reset(); intradayFlash.reset()
        connection.value = if (reason != null) Connection.UNAUTHORIZED else Connection.UNKNOWN
    }

    // ================================================================= settings
    fun setTheme(mode: String) { prefs.themeMode = mode; theme.value = mode }
    fun setLanguage(code: String) {
        prefs.language = code; nz.nst.nasdaqscanner.core.I18n.lang = code; language.value = code
    }
    fun setAutoRefresh(on: Boolean) { prefs.autoRefresh = on; autoRefresh.value = on; wakeUp?.cancel() }
    fun setRefreshSeconds(s: Int) {
        policy.intervalSeconds = s; prefs.refreshSeconds = policy.intervalSeconds
        refreshSeconds.value = policy.intervalSeconds; wakeUp?.cancel()
    }
    fun setFlashEnabled(on: Boolean) { prefs.flashEnabled = on; flashEnabled.value = on }
    fun setFlashMs(ms: Int) { prefs.flashMs = ms; flashMs.value = ms }
    fun setReduceMotion(on: Boolean) { prefs.reduceMotion = on; reduceMotion.value = on }
    fun clearCache() { api.clearCache() }

    private fun loadPresets(): List<FilterPreset> = try {
        ScannerJson.decodeFromString(ListSerializer(FilterPreset.serializer()), prefs.presetsJson)
    } catch (e: Exception) { emptyList() }

    fun savePreset(name: String) {
        val n = name.trim().take(30).ifBlank { return }
        val list = presets.value.filterNot { it.name == n } + FilterPreset(n, filter.value)
        presets.value = list.takeLast(12)
        prefs.presetsJson = ScannerJson.encodeToString(ListSerializer(FilterPreset.serializer()), presets.value)
    }
    fun deletePreset(name: String) {
        presets.value = presets.value.filterNot { it.name == name }
        prefs.presetsJson = ScannerJson.encodeToString(ListSerializer(FilterPreset.serializer()), presets.value)
    }

    // ================================================================= loading
    private fun markSuccess() { policy.onSuccess(); connection.value = Connection.CONNECTED; lastSuccess.value = Instant.now() }

    /** Loads one section. Skips if the same section is already in flight (no overlapping requests). */
    private fun <T, R> load(name: String, target: MutableStateFlow<Load<T>>, call: suspend () -> ApiResult<R>,
                            onSuccess: (R) -> Unit = {}, map: (R) -> T) {
        if (!_loggedIn.value || !policy.shouldStart(name)) return
        target.update { it.copy(loading = true) }
        lastAttempt.value = Instant.now()
        viewModelScope.launch {
            try {
                when (val r = call()) {
                    is ApiResult.Success -> { target.value = Load(map(r.value), updatedAt = Instant.now()); markSuccess(); onSuccess(r.value) }
                    is ApiResult.Unauthorized -> logout("Session ended: the token is no longer valid. Sign in again.")
                    is ApiResult.Offline -> {
                        policy.onFailure()
                        connection.value = if (target.value.data != null || lastSuccess.value != null) Connection.RECONNECTING else Connection.OFFLINE
                        target.update { it.copy(loading = false, offline = true, error = "Offline — showing last data") }
                    }
                    is ApiResult.Failure -> {
                        policy.onFailure(); connection.value = Connection.RECONNECTING
                        target.update { it.copy(loading = false, offline = false, error = r.message) }
                    }
                }
            } finally { policy.finished(name) }
        }
    }

    private fun flashFrom(tracker: FlashTracker, prefix: String, rows: List<ResultRow>, intradayRows: Boolean) {
        val dirs = tracker.update(FlashTracker.rowSnapshot(rows, intradayRows))
        if (dirs.isNotEmpty() && flashEnabled.value && !reduceMotion.value) {
            flash.value = FlashEvent(dirs.mapKeys { "$prefix|${it.key}" }, System.currentTimeMillis())
        }
    }

    fun refreshMarket() = load("market", market, { api.market() }) { it }
    fun refreshRanking() = load("ranking", ranking, { api.ranking(limit = 500) },
        onSuccess = { flashFrom(dailyFlash, "D", it.rows, false) }) { it }
    fun refreshIntraday() = load("intraday", intraday, { api.intraday() },
        onSuccess = { flashFrom(intradayFlash, "I", it.rows, true) }) { it }
    fun refreshAlerts() = load("alerts", alerts, { api.alerts(includeSuppressed = showSuppressed.value) },
        onSuccess = { response ->
            // First install / first version with read-state support: baseline the existing server history.
            // Keep the alerts visible, but do not badge the entire historical backlog as newly unread.
            // Later alerts remain unread; notification delivery has its own independent lastNotifiedId.
            if (prefs.readState == null) {
                readState.update { it.markAllRead(response.alerts) }
                prefs.readState = readState.value.encode()
            }
        }) { it.alerts }
    fun refreshWatchlist() = load("watchlist", watchlist, { api.watchlist() },
        onSuccess = { r -> prefs.watchlistCache = r.watchlist.map { it.symbol }.toSet() }) { it.watchlist }
    fun checkForUpdates() = load("app_latest", appLatest, { latestRelease() }) { it }
    fun refreshEvaluation() = load("evaluation", evaluation, { api.evaluation() }) { it }
    fun refreshBacktest() = load("backtest", backtest, { api.backtest() }) { it }
    fun refreshSetups() = load("setups", setups, { api.setups() }) { it }
    // ---- Trade Ideas + Portfolio (0.7.0)
    val ideas = MutableStateFlow(Load<nz.nst.nasdaqscanner.core.IdeasResponse>())
    val ideasDecision = MutableStateFlow(prefs.ideasDecision)
    val ideasHorizon = MutableStateFlow(prefs.ideasHorizon)
    val ideasSort = MutableStateFlow(prefs.ideasSort)
    val ideasTopN = MutableStateFlow(prefs.ideasTopN)
    val ideasShowShadow = MutableStateFlow(prefs.ideasShowShadow)
    val marquee = MutableStateFlow(prefs.marquee)
    fun setMarquee(on: Boolean) { prefs.marquee = on; marquee.value = on }
    /** Explicit "Check for updates": always shows Checking → result (never silently reuses the cached answer). */
    val updateCheck = MutableStateFlow<String?>(null)
    fun checkForUpdatesNow() {
        updateCheck.value = "checking"
        viewModelScope.launch {
            api.clearCache()
            when (val r = latestRelease()) {
                is ApiResult.Success -> { appLatest.value = Load(r.value, updatedAt = Instant.now()); updateCheck.value = "done" }
                is ApiResult.Offline -> updateCheck.value = "error: offline"
                is ApiResult.Failure -> updateCheck.value = "error: ${r.message}"
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            }
        }
    }
    // ---- In-app update (0.9.5): GitHub is asked directly as well as the server, and the APK is downloaded,
    // checksum-verified and handed to Android's installer from inside the app.
    private val ghHttp by lazy {
        okhttp3.OkHttpClient.Builder().connectTimeout(15, java.util.concurrent.TimeUnit.SECONDS)
            .readTimeout(30, java.util.concurrent.TimeUnit.SECONDS).build()
    }
    private suspend fun latestRelease(): ApiResult<AppLatestResponse> = kotlinx.coroutines.coroutineScope {
        val gh = async { AppUpdate.fetchLatestFromGitHub(ghHttp) }
        val srv = api.appLatest()
        val g = gh.await()
        when (srv) {
            is ApiResult.Success -> ApiResult.Success(srv.value.copy(android = AppUpdate.merge(srv.value.android, g)))
            is ApiResult.Unauthorized -> srv
            is ApiResult.Offline, is ApiResult.Failure -> if (g != null) ApiResult.Success(AppLatestResponse(android = g)) else srv
        }
    }
    /** null = idle; "downloading:NN" percent; "permission"; "installing"; "error:<reason>". */
    val install = MutableStateFlow<String?>(null)
    val updatePromptDismissed = MutableStateFlow(prefs.updatePromptDismissed)
    fun dismissUpdatePrompt(version: String) { prefs.updatePromptDismissed = version; updatePromptDismissed.value = version }
    private var installJob: Job? = null
    fun downloadAndInstall(rel: AndroidRelease) {
        val ctx = getApplication<Application>()
        val url = Versions.apkUrl(rel) ?: run { install.value = "error:not an official release link"; return }
        if (installJob?.isActive == true) return
        if (!Installer.canInstall(ctx)) {
            install.value = "permission"
            try { Installer.openInstallPermissionSettings(ctx) } catch (e: Exception) { install.value = "error:cannot open settings" }
            return
        }
        installJob = viewModelScope.launch {
            install.value = "downloading:0"
            val dest = Installer.apkFile(ctx, rel.latestVersion)
            val r = AppUpdate.download(ghHttp, url, dest) { done, total ->
                if (total > 0) install.value = "downloading:" + (done * 100 / total).coerceIn(0, 100)
            }
            when (r) {
                is AppUpdate.Result.Failed -> install.value = "error:" + r.reason
                is AppUpdate.Result.Ok -> {
                    if (Installer.sameSigner(ctx, r.file) == false) {
                        r.file.delete(); install.value = "error:signing key differs; file rejected"; return@launch
                    }
                    install.value = "installing"
                    try { Installer.launch(ctx, r.file) } catch (e: Exception) { install.value = "error:cannot open installer" }
                }
            }
        }
    }
    init {
        // On every app start: drop old downloaded APKs and check for a new version (prompt shown by AppRoot).
        viewModelScope.launch {
            delay(2_500)
            Installer.cleanup(getApplication())
            if (_loggedIn.value && stale(appLatest.value.updatedAt, 60)) checkForUpdates()
        }
    }
    val ideasList = LazyListState()
    val portfolio = MutableStateFlow(Load<nz.nst.nasdaqscanner.core.PortfolioResponse>())
    val transactions = MutableStateFlow(Load<List<nz.nst.nasdaqscanner.core.Transaction>>())
    val importResult = MutableStateFlow<nz.nst.nasdaqscanner.core.ImportResult?>(null)
    val portfolioMessage = MutableStateFlow<String?>(null)
    private var pendingCsv: String? = null
    fun refreshIdeas() = load("ideas", ideas, {
        api.ideas(ideasHorizon.value, ideasSort.value, nz.nst.nasdaqscanner.core.Ideas.limitFor(ideasTopN.value), ideasShowShadow.value)
    }) { it }
    fun refreshPortfolio() = load("portfolio", portfolio, { api.portfolio() }) { it }
    val imports = MutableStateFlow(Load<List<nz.nst.nasdaqscanner.core.ImportBatch>>())
    fun refreshImports() = load("imports", imports, { api.imports() }) { it.imports }
    fun rollbackImport(id: Long) = portfolioCall("Import #$id rolled back") { api.rollbackImport(id) }

    /** Lightweight change detection (tiny, ETag-cached request): lists re-load only when the backend's
     *  Trade Ideas version changes, so states update on any screen without manual refresh. */
    val ideasMeta = MutableStateFlow<nz.nst.nasdaqscanner.core.IdeasVersion?>(null)
    private var ideasVersionSeen: Long = -1
    fun checkIdeasVersion() {
        if (!_loggedIn.value || !policy.shouldStart("ideas_version")) return
        viewModelScope.launch {
            try {
                val r = api.ideasVersion()
                if (r is ApiResult.Success) {
                    ideasMeta.value = r.value
                    if (r.value.version != ideasVersionSeen) {
                        val first = ideasVersionSeen < 0
                        ideasVersionSeen = r.value.version
                        if (!first || ideas.value.data == null) refreshIdeas()
                        if (!first) { refreshPortfolio(); refreshAlerts(); detail.value?.symbol?.let { reloadIdea(it) } }
                    }
                }
            } finally { policy.finished("ideas_version") }
        }
    }
    private fun reloadIdea(sym: String) = viewModelScope.launch {
        val id = api.idea(sym, ideasHorizon.value)
        if (id is ApiResult.Success) detail.update { if (it?.symbol == sym) it.copy(idea = id.value) else it }
    }
    fun refreshTransactions() = load("transactions", transactions, { api.transactions() }) { it.transactions }
    fun setIdeasDecision(d: String) { ideasDecision.value = d; prefs.ideasDecision = d }
    fun setIdeasHorizon(h: String) { ideasHorizon.value = h; prefs.ideasHorizon = h; refreshIdeas() }
    fun setIdeasSort(s: String?) { ideasSort.value = s; prefs.ideasSort = s; refreshIdeas() }
    fun setIdeasTopN(n: Int) { ideasTopN.value = n; prefs.ideasTopN = n; refreshIdeas() }
    fun setIdeasShowShadow(on: Boolean) { ideasShowShadow.value = on; prefs.ideasShowShadow = on; refreshIdeas() }

    private fun afterPortfolioChange(msg: String) {
        // The backend re-evaluated every Trade Idea in the same transaction; reload what depends on ownership.
        portfolioMessage.value = msg; refreshPortfolio(); refreshTransactions(); refreshIdeas(); refreshImports()
        checkIdeasVersion()
    }
    // ---- web dashboard accounts (Settings): the app's access token acts as admin on the backend
    val webAccounts = MutableStateFlow(Load<List<nz.nst.nasdaqscanner.core.WebAccount>>())
    val webAccountMessage = MutableStateFlow<String?>(null)
    fun refreshWebAccounts() = load("web_accounts", webAccounts, { api.webAccounts() }) { it.accounts }
    private fun webAccountCall(ok: String, call: suspend () -> ApiResult<Unit>) = viewModelScope.launch {
        webAccountMessage.value = null
        when (val r = call()) {
            is ApiResult.Success -> { webAccountMessage.value = ok; refreshWebAccounts() }
            is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            is ApiResult.Offline -> webAccountMessage.value = "Offline: nothing changed"
            is ApiResult.Failure -> webAccountMessage.value = r.message
        }
    }
    fun createWebAccount(username: String, password: String, role: String) =
        webAccountCall("Account created") { api.createWebAccount(username, password, role) }
    fun setWebAccountPassword(id: Long, password: String) =
        webAccountCall("Password changed") { api.setWebAccountPassword(id, password) }
    fun deleteWebAccount(id: Long) = webAccountCall("Account deleted") { api.deleteWebAccount(id) }

    private fun portfolioCall(ok: String, call: suspend () -> ApiResult<Unit>) = viewModelScope.launch {
        when (val r = call()) {
            is ApiResult.Success -> afterPortfolioChange(ok)
            is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            is ApiResult.Offline -> portfolioMessage.value = "Offline: nothing changed"
            is ApiResult.Failure -> portfolioMessage.value = "Not saved: ${r.message}"
        }
    }
    fun addTransaction(t: nz.nst.nasdaqscanner.core.NewTransaction) =
        portfolioCall("Transaction saved") { api.addTransaction(t) }
    fun deleteTransaction(id: Long) = portfolioCall("Transaction deleted") { api.deleteTransaction(id) }
    fun confirmHoldings() = portfolioCall("Holdings confirmed as up to date") { api.confirmPortfolio() }

    /** CSV import: always a dry run first; the owner then confirms the preview to import. */
    fun previewCsv(text: String) {
        if (text.length > 2_000_000) { portfolioMessage.value = "File too large (max 2 MB)"; return }
        pendingCsv = text
        viewModelScope.launch {
            when (val r = api.importCsv(text, dryRun = true)) {
                is ApiResult.Success -> importResult.value = r.value
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
                is ApiResult.Offline -> portfolioMessage.value = "Offline: CSV not checked"
                is ApiResult.Failure -> portfolioMessage.value = "CSV not accepted: ${r.message}"
            }
        }
    }
    fun confirmImport() {
        val text = pendingCsv ?: return
        viewModelScope.launch {
            when (val r = api.importCsv(text, dryRun = false)) {
                is ApiResult.Success -> {
                    importResult.value = null; pendingCsv = null
                    afterPortfolioChange("Imported ${r.value.added} transaction(s); ${r.value.duplicatesSkipped} duplicate(s) skipped")
                }
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
                is ApiResult.Offline -> portfolioMessage.value = "Offline: nothing imported"
                is ApiResult.Failure -> portfolioMessage.value = "Import failed: ${r.message}"
            }
        }
    }
    fun cancelImport() { importResult.value = null; pendingCsv = null }
    fun clearPortfolioMessage() { portfolioMessage.value = null }

    val status = MutableStateFlow(Load<nz.nst.nasdaqscanner.core.StatusLite>())
    fun refreshStatus() = load("status", status, { api.status() }) { it }

    /** Watchlist sparklines: last 30 daily closes per watched symbol (≤ 20 symbols, at most every 30 min; ETag). */
    val watchSparks = MutableStateFlow<Map<String, List<Double>>>(emptyMap())
    private var sparksAt: Instant? = null
    fun loadSparks() {
        val syms = watchlist.value.data.orEmpty().map { it.symbol }.take(20)
        if (syms.isEmpty() || !stale(sparksAt, 30) || !policy.shouldStart("sparks")) return
        viewModelScope.launch {
            try {
                val out = HashMap<String, List<Double>>()
                for (sym in syms) {
                    val r = api.bars(sym, "1Day", 30)
                    if (r is ApiResult.Success) out[sym] = r.value.bars.map { it.close }
                }
                watchSparks.value = out; sparksAt = Instant.now()
            } finally { policy.finished("sparks") }
        }
    }
    fun setDetailAdvanced(on: Boolean) { prefs.detailAdvanced = on; detailAdvanced.value = on }
    fun setAlertsImportantOnly(on: Boolean) { alertsImportantOnly.value = on }

    private fun stale(at: Instant?, minutes: Long) = at == null || Duration.between(at, Instant.now()).toMinutes() >= minutes

    /** Refreshes ONLY what the visible screen needs (+ the light market status). */
    fun refreshVisible() {
        refreshMarket()
        checkIdeasVersion()
        val top = routes.value.lastOrNull()
        when {
            top is Route.Detail -> Unit
            top is Route.About -> { if (stale(appLatest.value.updatedAt, 60)) checkForUpdates(); refreshStatus() }
            top is Route.Analytics -> refreshEvaluation()
            top is Route.Backtest -> if (stale(backtest.value.updatedAt, 10)) refreshBacktest()
            top is Route.Settings -> if (stale(appLatest.value.updatedAt, 60)) checkForUpdates()
            top != null -> Unit
            else -> when (tab.value) {
                Tab.DASHBOARD -> {
                    refreshRanking(); refreshIntraday(); refreshAlerts(); refreshWatchlist(); refreshSetups(); refreshIdeas()
                    if (stale(evaluation.value.updatedAt, 30)) refreshEvaluation()
                }
                Tab.SCANNER -> when {
                    scannerMode.value.usesSetups -> refreshSetups()
                    scannerMode.value == ScannerMode.DAILY -> refreshRanking()
                    else -> refreshIntraday()
                }
                Tab.IDEAS -> { refreshIdeas(); if (portfolio.value.data == null) refreshPortfolio() }
                Tab.PORTFOLIO -> {
                    refreshPortfolio(); refreshWatchlist(); refreshSetups()
                    if (stale(imports.value.updatedAt, 10)) refreshImports()
                    if (stale(ranking.value.updatedAt, 5)) refreshRanking()
                    if (stale(transactions.value.updatedAt, 10)) refreshTransactions()
                }
                Tab.ALERTS -> refreshAlerts()
            }
        }
    }

    /** Manual refresh (button / pull): refresh now and restart the countdown. */
    /** Pull-to-refresh spinner only for a MANUAL refresh. Automatic refreshes update values in place (no spinner,
     *  no skeleton, no full-screen redraw): only changed cells re-render (and flash when Smart Value Flash is on). */
    val manualRefreshing = MutableStateFlow(false)
    fun refreshNow() {
        manualRefreshing.value = true
        refreshVisible(); wakeUp?.cancel()
        viewModelScope.launch { delay(900); manualRefreshing.value = false }
    }

    /**
     * Foreground refresh loop, run by MainActivity only while the app is visible (paused in the background).
     * Reads stored backend results only; never triggers data collection or the scanner.
     */
    suspend fun runRefreshLoop() {
        if (_loggedIn.value) refreshVisible()
        while (true) {
            val seconds = if (autoRefresh.value) policy.nextDelaySeconds() else 3600
            nextRefreshAt.value = if (autoRefresh.value) Instant.now().plusSeconds(seconds.toLong()) else null
            val j = viewModelScope.launch { delay(seconds * 1000L) }
            wakeUp = j
            j.join()                                       // cancelled by manual refresh / settings change
            if (_loggedIn.value && autoRefresh.value && !j.isCancelled) refreshVisible()
        }
    }

    // ================================================================= navigation
    fun selectTab(t: Tab) { tab.value = t; routes.value = emptyList(); refreshVisible() }
    fun setScannerMode(m: ScannerMode) { scannerMode.value = m; refreshVisible() }
    fun open(r: Route) {
        routes.value = routes.value + r
        if (r is Route.Analytics) refreshEvaluation()
        if (r is Route.Backtest) refreshBacktest()
    }
    fun back(): Boolean {
        if (routes.value.isEmpty()) return false
        val popped = routes.value.last()
        routes.value = routes.value.dropLast(1)
        if (popped is Route.Detail) detail.value = null
        return true
    }

    // ================================================================= actions
    fun toggleSuppressed() { showSuppressed.value = !showSuppressed.value; refreshAlerts() }

    fun setSuppressed(a: Alert, suppressed: Boolean) = viewModelScope.launch {
        when (api.suppressAlert(a.id, suppressed)) {
            is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            else -> refreshAlerts()
        }
    }

    fun addWatch(symbol: String, note: String = "") {
        if (!Symbols.isValid(symbol)) { watchlist.update { it.copy(error = "Symbol must be 1-5 letters") }; return }
        viewModelScope.launch {
            when (val r = api.addWatch(symbol, note)) {
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
                is ApiResult.Success -> { refreshWatchlist(); checkIdeasVersion() }
                is ApiResult.Offline -> watchlist.update { it.copy(error = "Offline — not added") }
                is ApiResult.Failure -> watchlist.update { it.copy(error = r.message) }
            }
        }
    }

    fun removeWatch(symbol: String) = viewModelScope.launch {
        when (api.removeWatch(symbol)) {
            is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            else -> { refreshWatchlist(); checkIdeasVersion() }
        }
    }

    fun isWatched(symbol: String): Boolean = watchlist.value.data?.any { it.symbol == symbol } == true

    fun openDetail(symbol: String, row: ResultRow? = null) {
        val sym = Symbols.normalize(symbol)
        val known = row ?: ranking.value.data?.rows?.firstOrNull { it.symbol == sym }
            ?: intraday.value.data?.rows?.firstOrNull { it.symbol == sym }
        detail.value = DetailState(sym, known)
        open(Route.Detail(sym))
        if (watchlist.value.data == null) refreshWatchlist()
        loadDetailBars()
        viewModelScope.launch {
            val su = api.symbolSetup(sym)
            if (su is ApiResult.Success) detail.update { if (it?.symbol == sym) it.copy(setup = su.value) else it }
            val id = api.idea(sym, ideasHorizon.value)
            if (id is ApiResult.Success) detail.update { if (it?.symbol == sym) it.copy(idea = id.value) else it }
            val r = api.alerts(symbol = sym, limit = 20)
            if (r is ApiResult.Success) detail.update { if (it?.symbol == sym) it.copy(alerts = r.value.alerts) else it }
        }
    }

    fun setDetailTimeframe(tf: String) { detail.update { it?.copy(timeframe = tf) }; loadDetailBars() }

    private fun loadDetailBars() {
        val d = detail.value ?: return
        detail.update { it?.copy(bars = it.bars.copy(loading = true)) }
        viewModelScope.launch {
            val limit = if (d.timeframe == "1Day") 260 else 390      // ~1 year daily, ~5 sessions of 5-min (zoom/pan)
            val r = api.bars(d.symbol, d.timeframe, limit)
            detail.update { cur ->
                if (cur == null || cur.symbol != d.symbol) cur else cur.copy(bars = when (r) {
                    is ApiResult.Success -> Load(r.value, updatedAt = Instant.now())
                    is ApiResult.Offline -> cur.bars.copy(loading = false, offline = true, error = "Offline")
                    is ApiResult.Failure -> cur.bars.copy(loading = false, error = r.message)
                    is ApiResult.Unauthorized -> cur.bars
                })
            }
            if (r is ApiResult.Unauthorized) logout("Session ended. Sign in again.")
        }
    }

    fun search(q: String) {
        searchJob?.cancel()
        if (q.isBlank()) { searchResults.value = Load(); return }
        searchJob = viewModelScope.launch {
            delay(300)
            searchResults.update { it.copy(loading = true) }
            when (val r = api.search(q)) {
                is ApiResult.Success -> searchResults.value = Load(r.value.results, updatedAt = Instant.now())
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
                is ApiResult.Offline -> searchResults.value = Load(offline = true, error = "Offline")
                is ApiResult.Failure -> searchResults.value = Load(error = r.message)
            }
        }
    }

    /** Settings → Test connection: one market request; result shown in the connection status. */
    fun testConnection() = refreshMarket()

    fun backendUrl(): String = BuildConfig.BACKEND_URL

    // ================================================================= alert center & monitoring
    fun markRead(id: Long) { readState.update { it.markRead(id) }; prefs.readState = readState.value.encode() }
    fun markAllRead() {
        readState.update { it.markAllRead(alerts.value.data.orEmpty()) }; prefs.readState = readState.value.encode()
    }
    fun setSeverityFilter(s: Severity?) { severityFilter.value = s }
    fun setUnreadOnly(on: Boolean) { unreadOnly.value = on }

    /** Saves notification settings and (de)schedules the background check accordingly. */
    fun updateAlertSettings(change: (AlertSettings) -> AlertSettings) {
        val s = change(alertSettings.value)
        alertSettings.value = s; AlertMonitor.saveSettings(prefs, s)
        AlertMonitor.sync(getApplication<android.app.Application>(), s, _loggedIn.value)
    }

    /** Settings → "Check alerts now": one monitoring pass off the main thread. */
    fun checkAlertsNow() = viewModelScope.launch(kotlinx.coroutines.Dispatchers.IO) {
        try { AlertMonitor.runOnce(getApplication<android.app.Application>()) } catch (e: Exception) { prefs.lastMonitorResult = "error: ${e.javaClass.simpleName}" }
        monitorStatus.value = monitorLine()
    }
    val testNotifyResult = MutableStateFlow<String?>(null)
    fun sendTestNotification(critical: Boolean) {
        testNotifyResult.value = AlertMonitor.sendTest(getApplication<android.app.Application>(), alertSettings.value, critical)
    }
    fun refreshMonitorStatus() { monitorStatus.value = monitorLine() }
    private fun monitorLine(): String {
        val t = prefs.lastMonitorRun
        return if (t == 0L) "Not run yet" else
            "${nz.nst.nasdaqscanner.core.Fmt.bothZones(Instant.ofEpochSecond(t).toString(), NZ)} — ${prefs.lastMonitorResult}"
    }
}
