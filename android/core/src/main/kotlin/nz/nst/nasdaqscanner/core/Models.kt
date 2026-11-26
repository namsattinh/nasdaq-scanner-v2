package nz.nst.nasdaqscanner.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

// Wire models of the NASDAQ Scanner V2 API. Every numeric field is nullable: the backend returns
// null ("unavailable") instead of 0 when there is not enough data, and the app must show "—".

@Serializable
data class MarketInfo(
    val state: String = "closed",
    val dayType: String = "trading",
    val sessionDate: String? = null,
    val openUtc: String? = null,
    val closeUtc: String? = null,
    val earlyClose: Boolean = false,
    val nextOpenUtc: String? = null,
    val timezone: String = "America/New_York",
)

@Serializable
data class DataInfo(
    val feed: String = "sip",
    val realtime: Boolean = false,
    val feedDelayMinutes: Int = 20,
    val latestDailySession: String? = null,
    val latestDailyDataThrough: String? = null,
    val latestIntradayDataThrough: String? = null,
    val intradayLagMinutes: Int? = null,
)

@Serializable
data class MarketResponse(
    val serverTimeUtc: String,
    val version: String = "",
    val market: MarketInfo = MarketInfo(),
    val data: DataInfo = DataInfo(),
    val displayTz: String = "Pacific/Auckland",
)

@Serializable
data class ScanRun(
    val runId: String,
    val kind: String,
    val sessionDate: String? = null,
    val startedAt: String? = null,
    val finishedAt: String? = null,
    val feed: String = "sip",
    val realtime: Boolean = false,
    val dataThrough: String? = null,
    val stats: JsonObject? = null,
)

@Serializable
data class ScoreInfo(
    val score: Double? = null,
    val direction: String? = null,
    val components: Map<String, Double?> = emptyMap(),
    val coverage: Double = 0.0,
    val note: String = "",
)

@Serializable
data class Signals(
    val gapPct: Double? = null,
    val atr14Pct: Double? = null,
    val volumeZ: Double? = null,
    val volumeAcceleration: Double? = null,
    val avg20DollarVolume: Double? = null,
    val breakoutUp: Boolean? = null,
    val breakoutDown: Boolean? = null,
    val trendVsSma20: Double? = null,
    val roc5: Double? = null,
    val priceAcceleration: Double? = null,
    val consolidationRangeAtr: Double? = null,
    val consolidating: Boolean? = null,
    val unusualVolume: Boolean? = null,
    val gapUp: Boolean? = null,
    val gapDown: Boolean? = null,
    val cmf20: Double? = null,
)

@Serializable
data class Metrics(
    val closeLocation: Double? = null,
    val cmf20: Double? = null,
    val mfi14: Double? = null,
    val signals: Signals? = null,
    val score: ScoreInfo? = null,
    // intraday
    val barTs: String? = null,
    val slotEt: String? = null,
    val rvolSlot: Double? = null,
    val spike: Double? = null,
    @SerialName("momentum_15m") val momentum15m: Double? = null,
    val adSession: Double? = null,
    val vwap: Double? = null,
    val priceVsVwap: Double? = null,
)

@Serializable
data class ResultRow(
    val symbol: String,
    val rank: Int? = null,
    val isCandidate: Int = 0,
    val eligible: Int = 0,
    val price: Double? = null,
    val volume: Long? = null,
    val rvol: Double? = null,
    val changePct: Double? = null,
    val avg20Volume: Double? = null,
    val metrics: Metrics = Metrics(),
    val scoreRank: Int? = null,
) {
    val candidate: Boolean get() = isCandidate == 1
    val score: Double? get() = metrics.score?.score
}

@Serializable
data class CandidatesResponse(val run: ScanRun? = null, val rows: List<ResultRow> = emptyList())

@Serializable
data class RankingResponse(
    val run: ScanRun? = null,
    val total: Int = 0,
    val rows: List<ResultRow> = emptyList(),
    val note: String = "",
)

@Serializable
data class TrackedSymbol(val symbol: String, val rank: Int = 0, val sessionDate: String? = null)

@Serializable
data class IntradayResponse(
    val run: ScanRun? = null,
    val tracked: List<TrackedSymbol> = emptyList(),
    val rows: List<ResultRow> = emptyList(),
)

@Serializable
data class PriceBar(
    val ts: String,
    val sessionDate: String? = null,
    val open: Double,
    val high: Double,
    val low: Double,
    val close: Double,
    val volume: Long,
    val vwap: Double? = null,
    val feed: String = "sip",
)

@Serializable
data class SymbolMeta(
    val symbol: String,
    val name: String? = null,
    val classification: String? = null,
    val isCommon: Int? = null,
    val active: Int? = null,
)

@Serializable
data class BarsResponse(
    val symbol: String,
    val meta: SymbolMeta? = null,
    val timeframe: String = "1Day",
    val bars: List<PriceBar> = emptyList(),
)

@Serializable
data class SearchResponse(val results: List<SymbolMeta> = emptyList())

@Serializable
data class Alert(
    val id: Long,
    val createdAt: String,
    val symbol: String,
    val kind: String,
    val sessionDate: String? = null,
    val barTs: String? = null,
    val score: Double? = null,
    val feed: String = "sip",
    val realtime: Boolean = false,
    val quality: String = "normal",
    val suppressed: Boolean = false,
    val details: JsonObject? = null,
)

@Serializable
data class AlertsResponse(val alerts: List<Alert> = emptyList())

@Serializable
data class WatchItem(
    val symbol: String,
    val note: String = "",
    val addedAt: String? = null,
    val name: String? = null,
    val active: Int? = null,
    val lastClose: Double? = null,
    val lastSession: String? = null,
)

@Serializable
data class WatchlistResponse(val watchlist: List<WatchItem> = emptyList())

@Serializable
data class EvalStats(
    val n: Int = 0,
    val mean: Double? = null,
    val median: Double? = null,
    val stdev: Double? = null,
    val hitRate: Double? = null,
)

@Serializable
data class SignalRange(val start: String? = null, val end: String? = null, val sessions: Int = 0)

@Serializable
data class EvaluationReport(
    val generatedAt: String? = null,
    val error: String? = null,
    val signalRange: SignalRange? = null,
    val symbolsScanned: Int? = null,
    val horizonsSessions: List<Int> = emptyList(),
    val candidates: Map<String, Map<String, EvalStats>> = emptyMap(),
    val baselineEligible: Map<String, EvalStats> = emptyMap(),
    val scoreBuckets: Map<String, Map<String, EvalStats>> = emptyMap(),
    val limitations: List<String> = emptyList(),
    val method: String? = null,
)

@Serializable
data class EvaluationResponse(val report: EvaluationReport? = null, val note: String? = null, val storedAt: String? = null)
