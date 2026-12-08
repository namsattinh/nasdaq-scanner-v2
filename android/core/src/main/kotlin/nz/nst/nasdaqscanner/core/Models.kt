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
    /** (close − SMA20) / ATR14; information only, not part of the score (backend ≥ 0.10.0). */
    val extensionAtr: Double? = null,
    val overextendedUp: Boolean? = null,
    val overextendedDown: Boolean? = null,
)

@Serializable
data class Metrics(
    val closeLocation: Double? = null,
    val cmf20: Double? = null,
    val mfi14: Double? = null,
    val signals: Signals? = null,
    val score: ScoreInfo? = null,
    /** Experimental research layer (backend ≥ 0.12.0); null on older scans. */
    val setup: SetupBlock? = null,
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
    /** Rows that have a computed score (backend ≥ 0.11.0); null on older backends. 0 = run predates the score. */
    val scored: Int? = null,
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
    /** Executed trades in the bar (Alpaca "n"); NOT orders. Null for old rows / older servers. */
    val tradeCount: Long? = null,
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

// ------------------------------------------------------------------ Phase 5A backtest (GET /api/backtest)
@Serializable
data class BtStat(
    val n: Int = 0,
    val meanNet: Double? = null,
    val meanGross: Double? = null,
    val medianNet: Double? = null,
    val p10: Double? = null,
    val p90: Double? = null,
    val stdev: Double? = null,
    val meanCi95: List<Double>? = null,
    val winRate: Double? = null,
    val winRateCi95: List<Double>? = null,
    val profitFactor: Double? = null,
    val expectancyNet: Double? = null,
    val mfeMean: Double? = null,
    val maeMean: Double? = null,
    val insufficientSample: Boolean = false,
    val excessVsAllEligible: Double? = null,
)

@Serializable
data class BtDistribution(
    val edges: List<Double> = emptyList(),
    val counts: List<Int> = emptyList(),
    val below: Int = 0,
    val above: Int = 0,
    val width: Double = 0.01,
)

@Serializable
data class BtSignalEvaluation(
    val allEligible: Map<String, BtStat> = emptyMap(),
    @SerialName("distribution_5d_all_eligible") val distribution5d: BtDistribution = BtDistribution(),
    val bySignal: Map<String, Map<String, BtStat>> = emptyMap(),
    val byDimension: Map<String, Map<String, Map<String, BtStat>>> = emptyMap(),
    val byRegime: Map<String, Map<String, BtStat>> = emptyMap(),
    @SerialName("top_combinations_5d") val topCombinations: Map<String, Map<String, BtStat>> = emptyMap(),
)

@Serializable
data class BtEquityPoint(val session: String, val equity: Double, val benchmark: Double)

@Serializable
data class BtStrategy(
    val rules: String = "",
    val periods: Int = 0,
    val totalReturn: Double? = null,
    val benchmarkTotalReturn: Double? = null,
    val maxDrawdown: Double? = null,
    val benchmarkMaxDrawdown: Double? = null,
    val sharpeAnnualised: Double? = null,
    val sortinoAnnualised: Double? = null,
    val benchmarkSharpeAnnualised: Double? = null,
    val equityCurve: List<BtEquityPoint> = emptyList(),
    val note: String = "",
)

@Serializable
data class BtBand(val n: Int = 0, val meanNet: Double? = null)

@Serializable
data class BtWalkForward(val icScore: Double? = null, val bands: Map<String, BtBand> = emptyMap())

@Serializable
data class BtScoreAnalysis(
    val walkForward: Map<String, Map<String, BtWalkForward>> = emptyMap(),
    val splitSession: String? = null,
    @SerialName("redundant_pairs_abs_ge_0_8") val redundantPairs: List<String> = emptyList(),
    val note: String = "",
)

@Serializable
data class BtCoverage(
    val sessionsTotal: Int = 0,
    val signalSessions: Int = 0,
    val firstSignalSession: String? = null,
    val lastSignalSession: String? = null,
    val symbols: Int = 0,
    val events: Int = 0,
    val excludedCorporateAction: Int = 0,
    val missingEntryBar: Int = 0,
)

@Serializable
data class BtConfig(val costBps: Double = 0.0, val slippageBps: Double = 0.0, val topN: Int = 0, val hold: Int = 0)

@Serializable
data class BacktestReport(
    val generatedAt: String? = null,
    val error: String? = null,
    val coverage: BtCoverage = BtCoverage(),
    val config: BtConfig = BtConfig(),
    val holdingPeriods: List<Int> = listOf(1, 2, 3, 5, 10, 20),
    val signalEvaluation: BtSignalEvaluation = BtSignalEvaluation(),
    val scoreAnalysis: BtScoreAnalysis = BtScoreAnalysis(),
    val strategy: BtStrategy = BtStrategy(),
    val limitations: List<String> = emptyList(),
)

@Serializable
data class BacktestRun(val id: Int, val createdAt: String, val status: String, val seconds: Double? = null)

@Serializable
data class BacktestResponse(val run: BacktestRun? = null, val report: BacktestReport? = null, val note: String? = null)

/** A web dashboard account (GET /api/accounts). Passwords are never returned. */
@Serializable
data class WebAccount(
    val id: Long,
    val username: String,
    val role: String,
    val createdAt: String? = null,
    val createdBy: String? = null,
    val lastLoginAt: String? = null,
)

@Serializable
data class WebAccountsResponse(val accounts: List<WebAccount> = emptyList())
