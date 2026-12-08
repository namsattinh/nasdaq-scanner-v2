package nz.nst.nasdaqscanner.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.KSerializer
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonNamingStrategy
import kotlinx.serialization.serializer
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Result of an API call: the app renders Success, Unauthorized (back to login), Offline and Failure distinctly. */
sealed interface ApiResult<out T> {
    data class Success<T>(val value: T) : ApiResult<T>
    data object Unauthorized : ApiResult<Nothing>
    data class Offline(val reason: String) : ApiResult<Nothing>
    data class Failure(val httpCode: Int?, val message: String) : ApiResult<Nothing>
}

@OptIn(ExperimentalSerializationApi::class)
val ScannerJson: Json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
    namingStrategy = JsonNamingStrategy.SnakeCase
}

/**
 * Client for the NASDAQ Scanner V2 backend. Only this backend is contacted; no market-data vendor keys
 * exist in the app. The bearer token is attached per request and is never logged or put in errors.
 * Production base URLs must be HTTPS (enforced here and by the Android network security config).
 */
class ScannerApi(
    baseUrl: String,
    private val tokenProvider: () -> String?,
    client: OkHttpClient? = null,
    allowCleartextForTests: Boolean = false,
) {
    private val base: HttpUrl = baseUrl.trimEnd('/').toHttpUrl().also {
        require(it.isHttps || allowCleartextForTests) { "backend URL must use HTTPS" }
    }
    private val http: OkHttpClient = client ?: OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .callTimeout(45, TimeUnit.SECONDS)
        .retryOnConnectionFailure(true)
        .build()

    suspend fun market() = get<MarketResponse>("api/market")
    suspend fun candidates(date: String? = null, includeEligible: Boolean = false) =
        get<CandidatesResponse>("api/candidates", buildMap {
            date?.let { put("date", it) }
            if (includeEligible) put("include_eligible", "true")
        })
    suspend fun ranking(date: String? = null, limit: Int = 200, offset: Int = 0) =
        get<RankingResponse>("api/ranking", buildMap {
            date?.let { put("date", it) }
            put("limit", limit.toString()); put("offset", offset.toString())
        })
    suspend fun intraday() = get<IntradayResponse>("api/intraday")
    suspend fun bars(symbol: String, timeframe: String = "1Day", limit: Int = 120) =
        get<BarsResponse>("api/symbols/${Symbols.normalize(symbol)}/bars",
            mapOf("timeframe" to timeframe, "limit" to limit.toString()))
    suspend fun search(query: String, limit: Int = 20) =
        get<SearchResponse>("api/symbols", mapOf("q" to query.take(40), "limit" to limit.toString()))
    suspend fun alerts(symbol: String? = null, kind: String? = null, includeSuppressed: Boolean = false, limit: Int = 200) =
        get<AlertsResponse>("api/alerts", buildMap {
            symbol?.let { put("symbol", Symbols.normalize(it)) }
            kind?.let { put("kind", it) }
            if (includeSuppressed) put("include_suppressed", "true")
            put("limit", limit.toString())
        })
    suspend fun suppressAlert(id: Long, suppressed: Boolean): ApiResult<Unit> =
        send("POST", "api/alerts/$id/suppress", ScannerJson.encodeToString(SuppressBody.serializer(), SuppressBody(suppressed)))
    suspend fun watchlist() = get<WatchlistResponse>("api/watchlist")
    suspend fun addWatch(symbol: String, note: String = ""): ApiResult<Unit> =
        send("POST", "api/watchlist", ScannerJson.encodeToString(WatchBody.serializer(), WatchBody(Symbols.normalize(symbol), note.take(200))))
    suspend fun removeWatch(symbol: String): ApiResult<Unit> =
        send("DELETE", "api/watchlist/${Symbols.normalize(symbol)}", null)
    suspend fun evaluation() = get<EvaluationResponse>("api/evaluation")
    suspend fun backtest() = get<BacktestResponse>("api/backtest")
    suspend fun appLatest() = get<AppLatestResponse>("api/app/latest")
    suspend fun status() = get<StatusLite>("api/status")
    suspend fun setups(state: String? = null, limit: Int = 300) =
        get<SetupsResponse>("api/setups", buildMap { state?.let { put("state", it) }; put("limit", limit.toString()) })
    suspend fun symbolSetup(symbol: String) = get<SymbolSetupResponse>("api/symbols/${Symbols.normalize(symbol)}/setup")

    suspend fun ideas(horizon: String = "5", sort: String? = null, limit: Int = 10, includeShadow: Boolean = false) =
        get<IdeasResponse>("api/ideas", buildMap {
            put("horizon", horizon); sort?.let { put("sort", it) }; put("limit", limit.toString())
            put("mode", if (includeShadow) "experimental" else "validated")
        })
    suspend fun ideasVersion() = get<IdeasVersion>("api/ideas/version")
    suspend fun imports() = get<ImportsResponse>("api/portfolio/imports")
    suspend fun rollbackImport(id: Long): ApiResult<Unit> = send("POST", "api/portfolio/imports/$id/rollback", null)
    suspend fun idea(symbol: String, horizon: String = "5") =
        get<IdeaDetail>("api/symbols/${Symbols.normalize(symbol)}/idea", mapOf("horizon" to horizon))
    suspend fun portfolio() = get<PortfolioResponse>("api/portfolio")
    suspend fun transactions() = get<TransactionsResponse>("api/portfolio/transactions")
    suspend fun addTransaction(t: NewTransaction): ApiResult<Unit> =
        send("POST", "api/portfolio/transactions", ScannerJson.encodeToString(NewTransaction.serializer(), t.copy(symbol = Symbols.normalize(t.symbol))))
    suspend fun deleteTransaction(id: Long): ApiResult<Unit> = send("DELETE", "api/portfolio/transactions/$id", null)
    suspend fun confirmPortfolio(): ApiResult<Unit> = send("POST", "api/portfolio/confirm", null)
    suspend fun importCsv(csv: String, dryRun: Boolean): ApiResult<ImportResult> =
        sendFor("POST", "api/portfolio/import", ScannerJson.encodeToString(ImportBody.serializer(), ImportBody(csv, dryRun)), serializer())

    /** Checks a token without storing it: true only for HTTP 200 on an authenticated endpoint. */
    // ---- web dashboard accounts (backend >= 0.15.2; the app's access token acts as admin)
    suspend fun webAccounts() = get<WebAccountsResponse>("api/accounts")
    suspend fun createWebAccount(username: String, password: String, role: String): ApiResult<Unit> =
        send("POST", "api/accounts", ScannerJson.encodeToString(NewAccountBody.serializer(), NewAccountBody(username.trim(), password, role)))
    suspend fun setWebAccountPassword(id: Long, password: String): ApiResult<Unit> =
        send("POST", "api/accounts/$id/password", ScannerJson.encodeToString(PasswordBody.serializer(), PasswordBody(password)))
    suspend fun deleteWebAccount(id: Long): ApiResult<Unit> = send("DELETE", "api/accounts/$id", null)

    suspend fun verifyToken(token: String): ApiResult<MarketResponse> =
        execute(Request.Builder().url(url("api/market", emptyMap())).header("Authorization", "Bearer $token").get().build(),
            serializer())

    @Serializable private data class NewAccountBody(val username: String, val password: String, val role: String)
    @Serializable private data class PasswordBody(val password: String)
    @Serializable private data class SuppressBody(val suppressed: Boolean)
    @Serializable private data class WatchBody(val symbol: String, val note: String)
    @Serializable private data class ImportBody(val csv: String, val dryRun: Boolean)

    private fun url(path: String, query: Map<String, String>): HttpUrl {
        val b = base.newBuilder()
        path.split('/').filter { it.isNotEmpty() }.forEach { b.addPathSegment(it) }
        query.forEach { (k, v) -> b.addQueryParameter(k, v) }
        return b.build()
    }

    private suspend inline fun <reified T> get(path: String, query: Map<String, String> = emptyMap()): ApiResult<T> {
        val token = tokenProvider() ?: return ApiResult.Unauthorized
        val u = url(path, query)
        val b = Request.Builder().url(u).header("Authorization", "Bearer $token").get()
        etags[u.toString()]?.let { b.header("If-None-Match", it.first) }     // conditional GET: 304 if unchanged
        return execute(b.build(), serializer())
    }

    /** url -> (ETag, body) of the last 200 response; bounded so memory stays small. */
    private val etags = object : LinkedHashMap<String, Pair<String, String>>(32, 0.75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Pair<String, String>>?) = size > 40
    }

    /** Number of 304 responses served from the local copy (for diagnostics/tests). */
    @Volatile var notModifiedCount: Int = 0
        private set

    fun clearCache() = synchronized(etags) { etags.clear() }

    private suspend fun <T> sendFor(method: String, path: String, jsonBody: String, ser: KSerializer<T>): ApiResult<T> {
        val token = tokenProvider() ?: return ApiResult.Unauthorized
        return execute(Request.Builder().url(url(path, emptyMap())).header("Authorization", "Bearer $token")
            .method(method, jsonBody.toRequestBody(JSON)).build(), ser)
    }

    private suspend fun send(method: String, path: String, jsonBody: String?): ApiResult<Unit> {
        val token = tokenProvider() ?: return ApiResult.Unauthorized
        val rb = jsonBody?.toRequestBody(JSON) ?: ByteArray(0).toRequestBody(null)
        return when (val r = execute(Request.Builder().url(url(path, emptyMap())).header("Authorization", "Bearer $token")
            .method(method, rb).build(), kotlinx.serialization.json.JsonElement.serializer())) {
            is ApiResult.Success -> ApiResult.Success(Unit)
            is ApiResult.Unauthorized -> r
            is ApiResult.Offline -> r
            is ApiResult.Failure -> r
        }
    }

    private suspend fun <T> execute(req: Request, ser: KSerializer<T>): ApiResult<T> = withContext(Dispatchers.IO) {
        try {
            http.newCall(req).execute().use { resp ->
                val key = req.url.toString()
                when {
                    resp.code == 401 || resp.code == 403 -> ApiResult.Unauthorized
                    resp.code == 304 && synchronized(etags) { etags[key] } != null -> {
                        notModifiedCount++
                        decode(ser, synchronized(etags) { etags[key]!!.second }, 304)
                    }
                    !resp.isSuccessful -> ApiResult.Failure(resp.code, serverDetail(resp.body?.string()) ?: "Server error ${resp.code}")
                    else -> {
                        val text = resp.body?.string() ?: ""
                        val tag = resp.header("ETag")
                        if (tag != null && req.method == "GET") synchronized(etags) { etags[key] = tag to text }
                        decode(ser, text, resp.code)
                    }
                }
            }
        } catch (e: IOException) {
            // Message is the exception class only: never the URL, headers or token.
            ApiResult.Offline(e.javaClass.simpleName)
        }
    }

    /** The backend's own short, user-facing error text ({"detail": "..."}), if it sent one. */
    private fun serverDetail(text: String?): String? = try {
        val d = (ScannerJson.parseToJsonElement(text ?: "") as? kotlinx.serialization.json.JsonObject)?.get("detail")
        (d as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { it.isString }?.content?.take(200)
    } catch (e: kotlinx.serialization.SerializationException) { null } catch (e: IllegalArgumentException) { null }

    private fun <T> decode(ser: KSerializer<T>, text: String, code: Int): ApiResult<T> = try {
        ApiResult.Success(ScannerJson.decodeFromString(ser, text))
    } catch (e: kotlinx.serialization.SerializationException) {
        ApiResult.Failure(code, "Unexpected response from server")
    } catch (e: IllegalArgumentException) {
        ApiResult.Failure(code, "Unexpected response from server")
    }

    companion object {
        const val DEFAULT_BASE_URL = "https://nst-nasdaq-scanner.duckdns.org"
        private val JSON = "application/json".toMediaType()
    }
}

object Symbols {
    private val RE = Regex("^[A-Z]{1,5}$")
    fun normalize(s: String): String = s.trim().uppercase()
    fun isValid(s: String): Boolean = RE.matches(normalize(s))
}
