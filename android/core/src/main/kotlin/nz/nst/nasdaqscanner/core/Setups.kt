package nz.nst.nasdaqscanner.core

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull

/** Experimental research scores (backend SETUP_VERSION x1). Heuristic 0–100 ranks, NOT probabilities. */
@Serializable
data class ExpScores(
    val version: String? = null,
    val bullish: Double? = null,
    val bearish: Double? = null,
    val risk: Double? = null,
    val strength: Double? = null,
    val coverage: Double? = null,
    val note: String = "",
)

/** Quantified context for an active price-extension / chase-risk warning. */
@Serializable
data class ChaseRiskInfo(
    val price: Double? = null,
    val sma20: Double? = null,
    val distancePct: Double? = null,
    val extensionAtr: Double? = null,
    val riskLevel: String? = null,
    val guidance: String? = null,
)

/** One research state with its explanation. Not a trading instruction. */
@Serializable
data class StateInfo(
    val state: String? = null,
    val supporting: List<String> = emptyList(),
    val contradicting: List<String> = emptyList(),
    val risks: List<String> = emptyList(),
    val chaseRisk: ChaseRiskInfo? = null,
    val invalidation: String? = null,
    val invalidationLevel: Double? = null,
    val unavailableData: List<String> = emptyList(),
    val validation: String? = null,
    val previousState: String? = null,
    val since: String? = null,
    val age: Int? = null,
)

@Serializable
data class SetupBlock(
    val flags: Map<String, JsonElement> = emptyMap(),
    val scores: ExpScores? = null,
    val state: StateInfo? = null,
) {
    /** Names of the flags that are true (e.g. "quiet_accumulation"). */
    fun activeFlags(): List<String> = flags.filter { (k, v) ->
        k != "available" && (v as? JsonPrimitive)?.booleanOrNull == true }.keys.sorted()
    fun flagValue(name: String): Double? = (flags[name] as? JsonPrimitive)?.content?.toDoubleOrNull()
}

@Serializable
data class SetupDetail(val state: StateInfo? = null, val scores: ExpScores? = null, val flags: Map<String, JsonElement> = emptyMap())

@Serializable
data class SetupRow(
    val symbol: String,
    val state: String? = null,
    val since: String? = null,
    val age: Int? = null,
    val bullish: Double? = null,
    val bearish: Double? = null,
    val risk: Double? = null,
    val strength: Double? = null,
    val price: Double? = null,
    val changePct: Double? = null,
    val rvol: Double? = null,
    val score: Double? = null,
    val detail: SetupDetail? = null,
)

@Serializable
data class SetupsResponse(
    val sessionDate: String? = null,
    val setupVersion: String? = null,
    val counts: Map<String, Int> = emptyMap(),
    val rows: List<SetupRow> = emptyList(),
    val note: String = "",
)

@Serializable
data class SetupHistoryItem(val sessionDate: String, val state: String? = null, val bullish: Double? = null,
                            val bearish: Double? = null, val risk: Double? = null)

@Serializable
data class SymbolSetupLatest(
    val sessionDate: String? = null, val state: String? = null, val since: String? = null, val age: Int? = null,
    val bullish: Double? = null, val bearish: Double? = null, val risk: Double? = null, val strength: Double? = null,
    val detail: SetupDetail? = null,
)

@Serializable
data class SymbolSetupResponse(val symbol: String, val latest: SymbolSetupLatest? = null,
                               val history: List<SetupHistoryItem> = emptyList())

@Serializable
data class WorkerRun(val startedAt: String? = null, val finishedAt: String? = null, val status: String? = null)

@Serializable
data class WorkerInfo(val enabled: Boolean = false, val lastRun: WorkerRun? = null)

@Serializable
data class LastBackup(val createdAt: String? = null, val integrityOk: Int? = null, val uploaded: Int? = null)

/** Subset of /api/status used by About → System status (no secrets in this endpoint). */
@Serializable
data class StatusLite(val version: String? = null, val schemaVersion: Int? = null, val integrityOk: Boolean? = null,
                      val workers: Map<String, WorkerInfo> = emptyMap(), val lastBackup: LastBackup? = null)

/** Research states, their tone and plain-language meaning (shown in the app; never a buy/sell order). */
object States {
    enum class Tone { POSITIVE, CAUTION, NEGATIVE, NEUTRAL }

    data class Info(val label: String, val tone: Tone, val meaning: String)

    val ALL: Map<String, Info> = linkedMapOf(
        "EARLY WATCH" to Info("Early watch", Tone.NEUTRAL, "Early signs worth watching; no setup yet."),
        "SETUP FORMING" to Info("Setup forming", Tone.POSITIVE, "Tight range near resistance; waiting for a breakout."),
        "BULLISH SETUP" to Info("Bullish setup", Tone.POSITIVE, "Breakout with supporting signals; check the invalidation level."),
        "TREND CONTINUATION" to Info("Trend continuation", Tone.POSITIVE, "Rising 20-day trend with higher lows."),
        "CHASE RISK" to Info("Chase risk", Tone.CAUTION, "Already stretched far above its average; late entry risk."),
        "FAILED SETUP" to Info("Failed setup", Tone.NEGATIVE, "Breakout or gap failed; price closed back below."),
        "EXIT WATCH" to Info("Exit watch", Tone.NEGATIVE, "A previous bullish state is weakening."),
        "BEARISH SETUP" to Info("Bearish setup", Tone.NEGATIVE, "Bearish signals dominate."),
        "AVOID" to Info("Avoid", Tone.NEGATIVE, "Low price, low liquidity or high risk score."),
        "INSUFFICIENT DATA" to Info("Insufficient data", Tone.NEUTRAL, "Not enough history; nothing is guessed."),
    )

    fun info(state: String?): Info? = state?.let { ALL[it] }

    /** Dashboard / scanner groupings. */
    val BULLISH = setOf("BULLISH SETUP", "TREND CONTINUATION")
    val EARLY = setOf("EARLY WATCH", "SETUP FORMING")
    val BEARISH = setOf("BEARISH SETUP", "FAILED SETUP", "EXIT WATCH")
    val RISK = setOf("CHASE RISK", "AVOID")

    /** "Top opportunities": bullish or forming states with a risk score below 40, by bullish score. */
    fun topOpportunities(rows: List<SetupRow>, n: Int = 10): List<SetupRow> =
        rows.filter { (it.state in BULLISH || it.state == "SETUP FORMING") && (it.risk ?: 100.0) < 40.0 }
            .sortedWith(compareByDescending<SetupRow> { it.bullish ?: -1.0 }.thenBy { it.symbol }).take(n)

    fun inGroup(rows: List<SetupRow>, group: Set<String>): List<SetupRow> =
        rows.filter { it.state in group }.sortedWith(
            compareBy<SetupRow> { group.indexOf(it.state) }.thenByDescending { maxOf(it.bullish ?: 0.0, it.bearish ?: 0.0) }
                .thenBy { it.symbol })
}

/**
 * Position-size calculator (local, no defaults): the user enters capital and the % of capital they choose to risk.
 * Stop orders may fill worse than the stop (gaps): `gapNote` says so. Returns null for invalid input.
 */
object PositionSizer {
    data class Result(val shares: Long, val riskPerShare: Double, val maxLoss: Double, val positionValue: Double,
                      val positionPctOfCapital: Double, val gapNote: String)

    fun size(capital: Double?, riskPct: Double?, entry: Double?, stop: Double?): Result? {
        if (capital == null || riskPct == null || entry == null || stop == null) return null
        if (capital <= 0 || riskPct <= 0 || riskPct > 100 || entry <= 0 || stop <= 0 || stop >= entry) return null
        val rps = entry - stop
        val budget = capital * riskPct / 100
        val shares = kotlin.math.floor(budget / rps).toLong()
        if (shares <= 0) return null
        val value = shares * entry
        return Result(shares, rps, shares * rps, value, value / capital * 100,
            "A stop can fill below its level (overnight gaps, fast markets); the real loss can exceed the maximum shown.")
    }

    /** Hypothetical reward/risk for a user-entered target. Null when not meaningful. */
    fun rewardRisk(entry: Double?, stop: Double?, target: Double?): Double? {
        if (entry == null || stop == null || target == null || stop >= entry || target <= entry) return null
        return (target - entry) / (entry - stop)
    }
}
