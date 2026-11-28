package nz.nst.nasdaqscanner.core


import kotlinx.serialization.Serializable

/** One BUY / SELL / HOLD idea (backend DECISION_VERSION d1). Not a trading instruction. */
@Serializable
data class IdeaRow(
    val rank: Int = 0,
    val symbol: String,
    val name: String? = null,
    val decision: String,                  // BUY | SELL | HOLD
    val action: String? = null,            // SELL ALL | REDUCE | TAKE PROFIT (SELL only)
    val priority: Int? = null,
    val state: String? = null,
    val since: String? = null,
    val signalAgeSessions: Int? = null,
    val price: Double? = null,
    val changePct: Double? = null,
    val strength: Double? = null,
    val bullish: Double? = null,
    val bearish: Double? = null,
    val risk: Double? = null,
    val riskLevel: String? = null,
    val relativeTradeCount: Double? = null,
    val tradeCountAccel: Double? = null,
    val rvol: Double? = null,
    val dataThrough: String? = null,
    val reasons: List<String> = emptyList(),
    val oneLine: String = "",
    val official: Boolean = false,
    val expectedNetReturn: Double? = null,
    val winRate: Double? = null,
    val owned: Boolean = false,
    val shares: Double? = null,
    val avgCost: Double? = null,
    val unrealised: Double? = null,
    val unrealisedPct: Double? = null,
    val stage: String? = null,
    // dynamic state (backend ideas_state, v0.13.0)
    val researchState: String? = null,
    val firstDetected: String? = null,
    val lastEvaluated: String? = null,
    val lastUpdated: String? = null,
    val validUntil: String? = null,
    val dataDelayMin: Double? = null,
    val manualWatch: Boolean = false,
    val dataStale: Boolean = false,
    val pendingExit: Int = 0,
    val validated: Boolean = false,
    // aggressor-side trade counts (backend flow.py, v0.14.0): estimates, not exchange-reported orders
    val ratio: Double? = null,
    val ratioKind: String? = null,
    val brtc: Double? = null,
    val srtc: Double? = null,
    val buyPct: Double? = null,
    val sellPct: Double? = null,
    val imbalance: Double? = null,
    val flowMethod: String? = null,
    val baselineSessions: Int? = null,
)

@Serializable data class IdeasVersion(val version: Long = 0, val evaluatedAt: String? = null, val trigger: String? = null,
                                      val portfolioConfirmedAt: String? = null)

@Serializable
data class Transition(
    val at: String, val prevState: String, val newState: String, val action: String? = null, val mode: String = "experimental",
    val horizon: String = "*", val price: Double? = null, val prevScore: Double? = null, val newScore: Double? = null,
    val risk: Double? = null, val reason: String = "", val dataThrough: String? = null, val owned: Int = 0,
    val validated: Int = 0, val trigger: String = "",
)

@Serializable data class StateInfoTimes(val firstDetected: String? = null, val lastEvaluated: String? = null,
                                        val lastUpdated: String? = null, val validUntil: String? = null,
                                        val dataThrough: String? = null, val pendingExit: Int = 0, val manualWatch: Int = 0)

@Serializable data class ImportBatch(val id: Long, val createdAt: String, val reportType: String = "", val rowsParsed: Int = 0,
                                     val rowsAdded: Int = 0, val duplicates: Int = 0, val skipped: Int = 0,
                                     val rolledBackAt: String? = null)
@Serializable data class ImportsResponse(val imports: List<ImportBatch> = emptyList())

@Serializable data class SortOption(val key: String, val label: String, val enabled: Boolean, val reason: String? = null)

@Serializable
data class DecisionValidation(
    val verdict: String = "INSUFFICIENT EVIDENCE",
    val validated: Boolean = false,
    val events: Int? = null,
    val oosSessions: Int? = null,
    val stats: Map<String, kotlinx.serialization.json.JsonElement>? = null,
)

@Serializable
data class IdeasValidation(val backtestRun: Long? = null, val asOf: String? = null,
                           val status: Map<String, DecisionValidation> = emptyMap())

@Serializable
data class RoundTripCost(val orderUsd: Double? = null, val brokeragePerOrderUsd: Double? = null,
                         val fxPctEachWay: Double? = null, val slippageBpsEachWay: Double? = null,
                         val roundTripPct: Double? = null)

@Serializable
data class IdeasPortfolio(val held: Int = 0, val stale: Boolean = true, val confirmedAt: String? = null, val warning: String? = null)

@Serializable
data class IdeasResponse(
    val sessionDate: String? = null,
    val horizon: String = "5",
    val buy: List<IdeaRow> = emptyList(),
    val sell: List<IdeaRow> = emptyList(),
    val hold: List<IdeaRow> = emptyList(),
    val watch: List<IdeaRow> = emptyList(),
    val buyWatch: List<IdeaRow> = emptyList(),
    val sellWatch: List<IdeaRow> = emptyList(),
    val mode: String = "validated",
    val version: Long = 0,
    val evaluatedAt: String? = null,
    val counts: Map<String, Int> = emptyMap(),
    val shadowCounts: Map<String, Int> = emptyMap(),
    val officialCounts: Map<String, Int> = emptyMap(),
    val sortOptions: Map<String, List<SortOption>> = emptyMap(),
    val sortApplied: Map<String, String> = emptyMap(),
    val validation: IdeasValidation? = null,
    val costs: RoundTripCost? = null,
    val portfolio: IdeasPortfolio? = null,
    val emptyReason: String? = null,
    val note: String = "",
)

@Serializable data class IdeaPlain(
    val why: List<String> = emptyList(), val whyNow: String? = null, val earlyOrLate: String? = null,
    val evidenceFor: List<String> = emptyList(), val evidenceAgainst: List<String> = emptyList(),
    val risks: List<String> = emptyList(), val invalidation: String? = null, val potential: String? = null)

@Serializable data class TradeActivity(
    val executedTrades: Double? = null, val relativeTradeCount: Double? = null, val tradeCountZ: Double? = null,
    val tradeCountAccel: Double? = null, val avgTradeSize: Double? = null, val relativeTradeSize: Double? = null,
    val note: String = "")

@Serializable data class Pressure(
    val closeLocation: Double? = null, val cmf20: Double? = null, val mfi14: Double? = null, val rvol: Double? = null,
    val orderFlowImbalance: Double? = null, val note: String = "")

@Serializable data class Target(val label: String, val price: Double)

@Serializable data class IdeaLevels(
    val price: Double? = null, val sma20: Double? = null, val resistanceBreakoutLevel: Double? = null, val atr14: Double? = null,
    val entryReference: Double? = null, val stopReference: Double? = null, val invalidationLevel: Double? = null,
    val targets: List<Target> = emptyList(), val rewardRisk: Double? = null, val note: String = "")

@Serializable data class IdeaData(val source: String? = null, val dataThrough: String? = null, val coverage: Double? = null,
                                  val unavailable: List<String> = emptyList())

@Serializable
data class IdeaDetail(
    val symbol: String,
    val sessionDate: String? = null,
    val decision: String? = null,
    val action: String? = null,
    val official: Boolean = false,
    val validation: DecisionValidation? = null,
    val owned: Boolean = false,
    val position: Position? = null,
    val plain: IdeaPlain? = null,
    val tradeActivity: TradeActivity? = null,
    val pressure: Pressure? = null,
    val scores: ExpScores? = null,
    val levels: IdeaLevels? = null,
    val costs: RoundTripCost? = null,
    val data: IdeaData? = null,
    val note: String? = null,
    val history: List<Transition> = emptyList(),
    val stateInfo: StateInfoTimes? = null,
    val flow: FlowMetrics? = null,
)

/** Estimated buyer/seller-initiated executed trades vs the same time of day in earlier sessions. */
@Serializable
data class FlowMetrics(
    val method: String? = null, val baselineSessions: Int = 0, val trades: Long? = null,
    val buyTrades: Long? = null, val sellTrades: Long? = null, val rtc: Double? = null, val brtc: Double? = null,
    val srtc: Double? = null, val buyPct: Double? = null, val sellPct: Double? = null, val unknownPct: Double? = null,
    val imbalance: Double? = null, val through: String? = null, val note: String = "",
)

// ---- Portfolio ---------------------------------------------------------------------------------------------

@Serializable
data class Position(
    val symbol: String,
    val shares: Double = 0.0,
    val avgCost: Double? = null,
    val costBasis: Double? = null,
    val lastPrice: Double? = null,
    val priceAsOf: String? = null,
    val marketValue: Double? = null,
    val unrealised: Double? = null,
    val unrealisedPct: Double? = null,
    val realised: Double? = null,
    val fees: Double? = null,
    val fxFeesNzd: Double? = null,
    val investedNzd: Double? = null,
    val totalReturn: Double? = null,
    val held: Boolean = false,
    val firstBuy: String? = null,
    val lastTrade: String? = null,
    val transactions: Int = 0,
    val market: String? = null,
    /** False for holdings on other US markets (e.g. NYSE): held, but not scanned, so no SELL/HOLD idea. */
    val scannerCoverage: Boolean = true,
)

@Serializable data class PortfolioTotals(val marketValue: Double? = null, val cost: Double? = null, val unrealised: Double? = null,
                                         val realised: Double? = null, val fees: Double? = null, val fxFeesNzd: Double? = null)

@Serializable
data class PortfolioResponse(
    val positions: List<Position> = emptyList(),
    val heldSymbols: List<String> = emptyList(),
    val totals: PortfolioTotals? = null,
    val problems: List<String> = emptyList(),
    val confirmedAt: String? = null,
    val ageDays: Int? = null,
    val stale: Boolean = true,
    val note: String = "",
)

@Serializable
data class Transaction(val id: Long, val tradeDate: String, val symbol: String, val side: String, val quantity: Double,
                       val price: Double, val currency: String = "USD", val fee: Double = 0.0,
                       val fxRateNzdPerUsd: Double? = null, val fxFeeNzd: Double = 0.0, val source: String = "manual",
                       val note: String = "")

@Serializable data class TransactionsResponse(val transactions: List<Transaction> = emptyList())

@Serializable
data class NewTransaction(val tradeDate: String, val symbol: String, val side: String, val quantity: Double, val price: Double,
                          val fee: Double = 0.0, val fxRateNzdPerUsd: Double? = null, val fxFeeNzd: Double = 0.0,
                          val note: String = "")

@Serializable data class ImportErrorLine(val line: Int, val problems: List<String> = emptyList())

@Serializable
data class ImportResult(
    val mapping: Map<String, String> = emptyMap(),
    val unmappedColumns: List<String> = emptyList(),
    val missingRequired: List<String> = emptyList(),
    val errors: List<ImportErrorLine> = emptyList(),
    val parsed: Int = 0,
    val added: Int = 0,
    val duplicatesSkipped: Int = 0,
    val dryRun: Boolean = true,
    val reportType: String? = null,
    val newInFile: Int = 0,
    val importId: Long? = null,
    /** Server explanation when the file is a different Sharesies report (e.g. the holdings summary). */
    val hint: String? = null,
)

/** Pure presentation logic for the Trade Ideas tab (unit-tested in core). */
object Ideas {
    val HORIZONS = listOf("intraday" to "Intraday", "1" to "1 day", "3" to "3 days", "5" to "5 days", "10" to "10 days", "20" to "20 days")
    val TOP_N = listOf(3, 5, 10, 20, 50, 0)          // 0 = All; custom values are also accepted
    const val CUSTOM_MAX = 5000

    /** Server `limit` for a Top-N preference: 0 (All) maps to the server's "no limit". */
    fun limitFor(topN: Int): Int = if (topN <= 0) 0 else topN.coerceIn(1, CUSTOM_MAX)

    fun topLabel(n: Int) = if (n <= 0) "All" else "Top $n"

    /** A sort key stays selected only while the server reports it enabled; otherwise the server default is used. */
    fun effectiveSort(wanted: String?, options: List<SortOption>, applied: String?): String? =
        if (wanted != null && options.any { it.key == wanted && it.enabled }) wanted else applied

    val DECISIONS = listOf("BUY", "SELL", "HOLD", "WATCH")

    fun list(r: IdeasResponse, decision: String): List<IdeaRow> = when (decision) {
        "BUY" -> r.buy; "SELL" -> r.sell; "WATCH" -> r.watch; "BUY WATCH" -> r.buyWatch; "SELL WATCH" -> r.sellWatch
        else -> r.hold
    }

    /** The five simple groups of the Trade Ideas tab, in display order: (label, colour key, plain explanation). */
    val GROUPS = listOf(
        Triple("BUY", "BUY", "Possible new buys: buyers are unusually active and the price is going up."),
        Triple("SELL", "SELL", "Stocks you own with strong selling pressure: consider selling or reducing."),
        Triple("HOLD", "HOLD", "Stocks you own that still look healthy: keep them."),
        Triple("BUY WATCH", "BUY", "Not a buy yet. Keep an eye on these: they may turn into BUY."),
        Triple("SELL WATCH", "SELL", "Stocks you own with early warning signs: watch them closely."))

    /** "18.2×" — how many times more (estimated) buy or sell trades than normal for this time of day. */
    fun ratioText(v: Double?): String = v?.let { String.format(java.util.Locale.US, "%.1f×", it) } ?: "—"

    fun ratioCaption(row: IdeaRow): String = when (row.ratioKind) {
        "buy trades (est.)" -> "buy trades vs normal"
        "sell trades (est.)" -> "sell trades vs normal"
        else -> "all trades vs normal"
    }

    fun symbol(d: String) = when (d) { "BUY" -> "▲"; "SELL" -> "▼"; "WATCH" -> "◆"; else -> "●" }

    /** Exclusive state check (mirrors the backend guarantee): every symbol appears in at most one list. */
    fun isExclusive(r: IdeasResponse): Boolean {
        val all = (r.buy + r.sell + r.hold + r.watch.ifEmpty { r.buyWatch + r.sellWatch }).map { it.symbol }
        return all.size == all.toSet().size
    }

    /** Plain timeline label for one transition. */
    fun transitionLabel(t: Transition): String {
        val to = when (t.newState) {
            "POSITION CLOSED" -> "Position closed"; "EXPIRED" -> "Signal expired"; "INVALIDATED" -> "Signal invalidated"
            "NONE" -> "No signal"; else -> t.newState + (t.action?.let { " ($it)" } ?: "")
        }
        val from = if (t.prevState == "NONE") "" else "${t.prevState} → "
        return from + to
    }

    /** Empty-list explanation: honest, never a fabricated idea. */
    fun emptyText(r: IdeasResponse, decision: String, showingShadow: Boolean): String {
        val key = decision.lowercase()
        val shadow = r.shadowCounts[key] ?: 0
        if (r.emptyReason != null) return r.emptyReason
        val ownedList = decision == "SELL" || decision == "HOLD"
        if (ownedList && (r.portfolio?.held ?: 0) == 0) return "No holdings recorded. Import your Sharesies CSV or add transactions in Portfolio."
        if (ownedList && r.portfolio?.warning != null) return r.portfolio.warning
        if (!showingShadow && decision == "WATCH") return "WATCH is never validated. Switch to Experimental to see it (${r.shadowCounts["watch"] ?: 0})."
        if (!showingShadow && shadow > 0) return "No validated $decision ideas. $shadow unvalidated idea(s) are being tested in shadow mode."
        return "No $decision ideas meet the rules right now."
    }

    /** Text label that accompanies every colour (never colour alone). */
    fun badge(row: IdeaRow): String = row.action ?: row.decision

    fun riskText(level: String?) = when (level) { "HIGH" -> "High risk"; "MEDIUM" -> "Medium risk"; "LOW" -> "Low risk"; else -> "Risk n/a" }
}
