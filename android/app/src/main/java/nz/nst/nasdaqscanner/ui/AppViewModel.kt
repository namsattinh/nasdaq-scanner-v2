package nz.nst.nasdaqscanner.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import nz.nst.nasdaqscanner.BuildConfig
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.ApiResult
import nz.nst.nasdaqscanner.core.BarsResponse
import nz.nst.nasdaqscanner.core.EvaluationResponse
import nz.nst.nasdaqscanner.core.IntradayResponse
import nz.nst.nasdaqscanner.core.MarketResponse
import nz.nst.nasdaqscanner.core.RankingResponse
import nz.nst.nasdaqscanner.core.ResultRow
import nz.nst.nasdaqscanner.core.ScanFilter
import nz.nst.nasdaqscanner.core.ScannerApi
import nz.nst.nasdaqscanner.core.SymbolMeta
import nz.nst.nasdaqscanner.core.Symbols
import nz.nst.nasdaqscanner.core.WatchItem
import nz.nst.nasdaqscanner.security.Prefs
import nz.nst.nasdaqscanner.security.TokenStore
import java.time.Instant

/** One screen section's data with explicit loading / offline / error state. */
data class Load<T>(
    val data: T? = null,
    val loading: Boolean = false,
    val error: String? = null,
    val offline: Boolean = false,
    val updatedAt: Instant? = null,
)

enum class Tab(val label: String) { SCANNER("Scanner"), INTRADAY("Intraday"), ALERTS("Alerts"), WATCHLIST("Watchlist"), ANALYSIS("Analysis") }

data class DetailState(
    val symbol: String,
    val row: ResultRow? = null,
    val timeframe: String = "1Day",
    val bars: Load<BarsResponse> = Load(loading = true),
    val alerts: List<Alert> = emptyList(),
)

class AppViewModel(app: Application) : AndroidViewModel(app) {
    private val tokens = TokenStore(app)
    val prefs = Prefs(app)
    private val api = ScannerApi(BuildConfig.BACKEND_URL, { tokens.get() })

    private val _loggedIn = MutableStateFlow(tokens.get() != null)
    val loggedIn: StateFlow<Boolean> = _loggedIn.asStateFlow()
    private val _loginError = MutableStateFlow<String?>(null)
    val loginError: StateFlow<String?> = _loginError.asStateFlow()
    private val _loginBusy = MutableStateFlow(false)
    val loginBusy: StateFlow<Boolean> = _loginBusy.asStateFlow()

    val theme = MutableStateFlow(prefs.themeMode)
    val refreshMinutes = MutableStateFlow(prefs.autoRefreshMinutes)
    val tab = MutableStateFlow(Tab.SCANNER)

    val market = MutableStateFlow(Load<MarketResponse>())
    val ranking = MutableStateFlow(Load<RankingResponse>())
    val intraday = MutableStateFlow(Load<IntradayResponse>())
    val alerts = MutableStateFlow(Load<List<Alert>>())
    val showSuppressed = MutableStateFlow(false)
    val watchlist = MutableStateFlow(Load<List<WatchItem>>())
    val evaluation = MutableStateFlow(Load<EvaluationResponse>())
    val filter = MutableStateFlow(ScanFilter())
    val detail = MutableStateFlow<DetailState?>(null)
    val searchResults = MutableStateFlow(Load<List<SymbolMeta>>())
    private var searchJob: Job? = null

    fun login(token: String) {
        val t = token.trim()
        if (t.length < 16) { _loginError.value = "The token looks too short. Paste the full dashboard token."; return }
        _loginBusy.value = true; _loginError.value = null
        viewModelScope.launch {
            when (val r = api.verifyToken(t)) {
                is ApiResult.Success -> {
                    tokens.save(t); _loggedIn.value = true
                    market.value = Load(r.value, updatedAt = Instant.now())
                    refreshAll()
                }
                is ApiResult.Unauthorized -> _loginError.value = "Token not accepted by the server."
                is ApiResult.Offline -> _loginError.value = "Cannot reach the server. Check your internet connection."
                is ApiResult.Failure -> _loginError.value = "Server problem (${r.httpCode ?: "?"}). Try again later."
            }
            _loginBusy.value = false
        }
    }

    fun logout(reason: String? = null) {
        tokens.clear(); _loggedIn.value = false; _loginError.value = reason
        market.value = Load(); ranking.value = Load(); intraday.value = Load(); alerts.value = Load()
        watchlist.value = Load(); evaluation.value = Load(); searchResults.value = Load()
        detail.value = null
    }

    fun setTheme(mode: String) { prefs.themeMode = mode; theme.value = mode }
    fun setRefreshMinutes(m: Int) { prefs.autoRefreshMinutes = m; refreshMinutes.value = m }

    /** Generic loader: keeps the old data visible while refreshing; 401 ends the session. */
    private fun <T, R> load(target: MutableStateFlow<Load<T>>, call: suspend () -> ApiResult<R>, map: (R) -> T) {
        if (!_loggedIn.value) return
        target.update { it.copy(loading = true) }
        viewModelScope.launch {
            when (val r = call()) {
                is ApiResult.Success -> target.value = Load(map(r.value), updatedAt = Instant.now())
                is ApiResult.Unauthorized -> logout("Session ended: the token is no longer valid. Sign in again.")
                is ApiResult.Offline -> target.update { it.copy(loading = false, offline = true, error = "Offline — showing last data") }
                is ApiResult.Failure -> target.update { it.copy(loading = false, offline = false, error = r.message) }
            }
        }
    }

    fun refreshMarket() = load(market, { api.market() }) { it }
    fun refreshRanking() = load(ranking, { api.ranking(limit = 500) }) { it }
    fun refreshIntraday() = load(intraday, { api.intraday() }) { it }
    fun refreshAlerts() = load(alerts, { api.alerts(includeSuppressed = showSuppressed.value) }) { it.alerts }
    fun refreshWatchlist() = load(watchlist, { api.watchlist() }) { it.watchlist }
    fun refreshEvaluation() = load(evaluation, { api.evaluation() }) { it }

    fun refreshTab(t: Tab = tab.value) {
        refreshMarket()
        when (t) {
            Tab.SCANNER -> refreshRanking()
            Tab.INTRADAY -> refreshIntraday()
            Tab.ALERTS -> refreshAlerts()
            Tab.WATCHLIST -> refreshWatchlist()
            Tab.ANALYSIS -> refreshEvaluation()
        }
    }

    fun refreshAll() { refreshMarket(); refreshRanking(); refreshIntraday(); refreshAlerts(); refreshWatchlist(); refreshEvaluation() }

    /** Called by the foreground refresh loop: light market poll + the visible tab only (VM-friendly). */
    fun autoRefresh() { if (_loggedIn.value) refreshTab() }

    fun selectTab(t: Tab) { tab.value = t; refreshTab(t) }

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
                is ApiResult.Success -> refreshWatchlist()
                is ApiResult.Offline -> watchlist.update { it.copy(error = "Offline — not added") }
                is ApiResult.Failure -> watchlist.update { it.copy(error = r.message) }
            }
        }
    }

    fun removeWatch(symbol: String) = viewModelScope.launch {
        when (api.removeWatch(symbol)) {
            is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
            else -> refreshWatchlist()
        }
    }

    fun isWatched(symbol: String): Boolean = watchlist.value.data?.any { it.symbol == symbol } == true

    fun openDetail(symbol: String, row: ResultRow? = null) {
        val sym = Symbols.normalize(symbol)
        val known = row ?: ranking.value.data?.rows?.firstOrNull { it.symbol == sym }
            ?: intraday.value.data?.rows?.firstOrNull { it.symbol == sym }
        detail.value = DetailState(sym, known)
        loadDetailBars()
        viewModelScope.launch {
            val r = api.alerts(symbol = sym, limit = 20)
            if (r is ApiResult.Success) detail.update { it?.copy(alerts = r.value.alerts) }
        }
    }

    fun setDetailTimeframe(tf: String) { detail.update { it?.copy(timeframe = tf) }; loadDetailBars() }

    private fun loadDetailBars() {
        val d = detail.value ?: return
        detail.update { it?.copy(bars = it.bars.copy(loading = true)) }
        viewModelScope.launch {
            val limit = if (d.timeframe == "1Day") 120 else 156       // ~6 months / ~2 sessions of 5-min bars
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

    fun closeDetail() { detail.value = null }

    fun search(q: String) {
        searchJob?.cancel()
        if (q.isBlank()) { searchResults.value = Load(); return }
        searchJob = viewModelScope.launch {
            kotlinx.coroutines.delay(300)                        // debounce: one request per pause in typing
            searchResults.update { it.copy(loading = true) }
            when (val r = api.search(q)) {
                is ApiResult.Success -> searchResults.value = Load(r.value.results, updatedAt = Instant.now())
                is ApiResult.Unauthorized -> logout("Session ended. Sign in again.")
                is ApiResult.Offline -> searchResults.value = Load(offline = true, error = "Offline")
                is ApiResult.Failure -> searchResults.value = Load(error = r.message)
            }
        }
    }

    fun backendUrl(): String = BuildConfig.BACKEND_URL
}
