package nz.nst.nasdaqscanner.core

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import java.time.LocalTime

/** Alert severity shown in the alert center and used for notification channels. Derived on the phone from
 * documented server fields (kind, slot RVOL, volume spike, quality); the server's alert rules are unchanged. */
enum class Severity(val label: String) { INFO("Info"), WARNING("Warning"), CRITICAL("Critical") }

/** User settings for alert notifications (all local to the phone). */
@Serializable
data class AlertSettings(
    val notificationsEnabled: Boolean = false,           // opt-in: background check + notifications
    val minSeverity: Severity = Severity.WARNING,       // notify only at or above this severity
    val minRvolSlot: Double = 0.0,                       // extra client threshold for intraday alerts (0 = server rule only)
    val watchlistOnly: Boolean = false,
    val includeDaily: Boolean = false,                   // daily candidate summary notifications
    val quietEnabled: Boolean = true,
    val quietStartMinutes: Int = 22 * 60,                // 22:00 NZ
    val quietEndMinutes: Int = 7 * 60,                   // 07:00 NZ
    val criticalBypassesQuiet: Boolean = true,
    val cooldownMinutes: Int = 30,                       // per symbol, on the phone, on top of the server cooldown
    val sound: Boolean = true,
    val vibrate: Boolean = true,
    /** Trade Ideas transition types to notify (backend `transition`); experimental ones only when allowed. */
    val ideaTypes: Set<String> = IDEA_DEFAULT,
    val ideaExperimental: Boolean = true,
) {
    companion object {
        val COOLDOWN_CHOICES = listOf(0, 15, 30, 60, 120)
        val RVOL_CHOICES = listOf(0.0, 3.0, 5.0, 8.0)
        val IDEA_TYPES = linkedMapOf(
            "watch_to_buy" to "WATCH → BUY", "new_buy" to "New BUY opportunity", "buy_to_watch" to "BUY → WATCH",
            "hold_to_sell" to "HOLD → SELL", "holding_risk" to "Significant holding risk", "sell_to_hold" to "SELL → HOLD",
            "buy_to_hold" to "BUY → HOLD (after purchase)", "invalidated" to "Signal invalidated",
            "position_closed" to "Position closed", "strength_change" to "Significant strength change",
            "sell_watch" to "HOLD → SELL WATCH")
        val IDEA_DEFAULT = setOf("watch_to_buy", "new_buy", "buy_to_watch", "hold_to_sell", "holding_risk", "sell_to_hold",
            "invalidated", "sell_watch")
    }
}

object AlertRules {
    const val CRITICAL_RVOL = 8.0
    const val CRITICAL_SPIKE = 6.0

    private fun num(a: Alert, key: String): Double? = (a.details?.get(key) as? JsonPrimitive)?.doubleOrNull

    /** Research state named by a `setup` alert (e.g. "BULLISH SETUP"), else null. */
    fun setupState(a: Alert): String? = (a.details?.get("state") as? JsonPrimitive)?.content
    fun ideaTransition(a: Alert): String? = (a.details?.get("transition") as? JsonPrimitive)?.content
    fun ideaValidated(a: Alert): Boolean = (a.details?.get("validated") as? JsonPrimitive)?.content == "true"

    fun rvolSlot(a: Alert): Double? = num(a, "rvol_slot") ?: if (a.kind == "intraday_volume") a.score else null

    /**
     * - daily_candidate → INFO (end-of-day ranking, not urgent);
     * - intraday_volume → WARNING; CRITICAL when slot RVOL ≥ 8 or volume spike ≥ 6;
     * - quality other than "normal" (low price / low liquidity) is capped at WARNING;
     * - unknown kinds → INFO.
     */
    fun severity(a: Alert): Severity {
        val base = when (a.kind) {
            "intraday_volume" -> {
                val r = rvolSlot(a); val sp = num(a, "spike")
                if ((r != null && r >= CRITICAL_RVOL) || (sp != null && sp >= CRITICAL_SPIKE)) Severity.CRITICAL else Severity.WARNING
            }
            "setup" -> Severity.WARNING              // research-state transition (backend ≥ 0.12.0)
            // validated BUY/SELL/HOLD idea (backend ≥ 0.13.0): a SELL of a holding is CRITICAL, others WARNING
            "idea" -> when (ideaTransition(a)) {
                "hold_to_sell", "holding_risk" -> Severity.CRITICAL                 // risk to a holding first
                null -> if ((a.details?.get("decision") as? JsonPrimitive)?.content == "SELL") Severity.CRITICAL else Severity.WARNING
                else -> Severity.WARNING
            }
            else -> Severity.INFO
        }
        return if (a.quality != "normal" && base == Severity.CRITICAL) Severity.WARNING else base
    }

    /** True when [t] lies in the quiet window [start, end) (minutes of day), which may wrap past midnight. */
    fun inQuietHours(t: LocalTime, startMin: Int, endMin: Int): Boolean {
        val m = t.hour * 60 + t.minute
        return when {
            startMin == endMin -> false
            startMin < endMin -> m in startMin until endMin
            else -> m >= startMin || m < endMin
        }
    }

    enum class Skip { SUPPRESSED, SEVERITY, KIND, THRESHOLD, WATCHLIST, QUIET, COOLDOWN }

    /**
     * Decides whether one NEW alert (id above the last notified id) becomes a phone notification.
     * Returns null when it should notify, otherwise the reason it is skipped (still listed in the alert center).
     * [lastNotifiedAt] maps symbol → epoch seconds of the last notification for that symbol.
     */
    fun skipReason(a: Alert, s: AlertSettings, nowLocal: LocalTime, nowEpochSec: Long,
                   watchlist: Set<String>, lastNotifiedAt: Map<String, Long>): Skip? {
        if (a.suppressed) return Skip.SUPPRESSED
        if (a.kind == "daily_candidate" && !s.includeDaily) return Skip.KIND
        if (a.kind == "idea") {
            val t = ideaTransition(a)
            if (t != null && t !in s.ideaTypes) return Skip.KIND
            if (!ideaValidated(a) && !s.ideaExperimental) return Skip.KIND
        }
        val sev = severity(a)
        if (sev.ordinal < s.minSeverity.ordinal) return Skip.SEVERITY
        if (a.kind == "intraday_volume" && s.minRvolSlot > 0) {
            val r = rvolSlot(a)
            if (r == null || r < s.minRvolSlot) return Skip.THRESHOLD
        }
        if (s.watchlistOnly && a.symbol !in watchlist) return Skip.WATCHLIST
        if (s.quietEnabled && inQuietHours(nowLocal, s.quietStartMinutes, s.quietEndMinutes) &&
            !(sev == Severity.CRITICAL && s.criticalBypassesQuiet)) return Skip.QUIET
        val last = lastNotifiedAt[a.symbol]
        if (s.cooldownMinutes > 0 && last != null && nowEpochSec - last < s.cooldownMinutes * 60L) return Skip.COOLDOWN
        return null
    }

    /** New alerts strictly above [lastSeenId], oldest first (so notifications appear in order). */
    fun newSince(alerts: List<Alert>, lastSeenId: Long): List<Alert> = alerts.filter { it.id > lastSeenId }.sortedBy { it.id }
}

/**
 * Read/unread state: everything with id ≤ [readUpTo] is read ("mark all read"), plus individually
 * read ids above it. Bounded so it never grows without limit.
 */
data class ReadState(val readUpTo: Long = 0, val readIds: Set<Long> = emptySet()) {
    fun isRead(id: Long) = id <= readUpTo || id in readIds
    fun markRead(id: Long): ReadState = if (isRead(id)) this else
        copy(readIds = (readIds + id).let { if (it.size > MAX_IDS) it.sortedDescending().take(MAX_IDS).toSet() else it })
    fun markAllRead(alerts: List<Alert>): ReadState {
        val top = alerts.maxOfOrNull { it.id } ?: return this
        return ReadState(maxOf(readUpTo, top), readIds.filter { it > top }.toSet())
    }
    fun unread(alerts: List<Alert>) = alerts.count { !it.suppressed && !isRead(it.id) }
    fun encode(): String = "$readUpTo;" + readIds.joinToString(",")
    companion object {
        const val MAX_IDS = 500
        fun decode(s: String?): ReadState {
            if (s.isNullOrBlank()) return ReadState()
            val parts = s.split(';', limit = 2)
            val up = parts[0].toLongOrNull() ?: 0
            val ids = parts.getOrNull(1).orEmpty().split(',').mapNotNull { it.toLongOrNull() }.toSet()
            return ReadState(up, ids)
        }
    }
}

@Serializable
data class AndroidRelease(
    val latestVersion: String,
    val releasedAt: String? = null,
    val releaseUrl: String,
    val minSupportedVersion: String = "0.0.0",
    val signingCertSha256Prefix: String? = null,
    val notes: List<String> = emptyList(),
)

@Serializable
data class AppLatestResponse(val android: AndroidRelease? = null, val backendVersion: String? = null)

/** Semantic version helpers for the update check (X.Y.Z; any "-suffix" such as "-debug" is ignored). */
object Versions {
    fun parse(v: String): List<Int>? = v.trim().removePrefix("v").substringBefore('-').split('.')
        .let { p -> if (p.size == 3) p.map { it.toIntOrNull() ?: return null } else null }

    /** negative if a < b, 0 if equal, positive if a > b; null if either is not X.Y.Z. */
    fun compare(a: String, b: String): Int? {
        val x = parse(a) ?: return null; val y = parse(b) ?: return null
        for (i in 0..2) if (x[i] != y[i]) return x[i].compareTo(y[i])
        return 0
    }

    enum class Status { UP_TO_DATE, UPDATE_AVAILABLE, UPDATE_REQUIRED, UNKNOWN }

    /** Only links to this repository's GitHub releases are accepted (never an arbitrary download URL). */
    const val RELEASE_URL_PREFIX = "https://github.com/namsattinh/nasdaq-scanner-v2/releases/"

    /**
     * Direct link to the signed APK of a release (the asset name the Android workflow publishes), only for this
     * repository's `releases/tag/android-vX.Y.Z` pages; null otherwise. Android then downloads it and offers to install.
     */
    fun apkUrl(r: AndroidRelease): String? {
        val tag = r.releaseUrl.removePrefix(RELEASE_URL_PREFIX + "tag/")
        if (tag == r.releaseUrl || tag != "android-v" + r.latestVersion || parse(r.latestVersion) == null) return null
        return RELEASE_URL_PREFIX + "download/" + tag + "/nasdaq-scanner-" + r.latestVersion + ".apk"
    }

    fun status(current: String, r: AndroidRelease?): Status {
        if (r == null || !r.releaseUrl.startsWith(RELEASE_URL_PREFIX)) return Status.UNKNOWN
        val c = compare(current, r.latestVersion) ?: return Status.UNKNOWN
        val min = compare(current, r.minSupportedVersion)
        return when {
            min != null && min < 0 -> Status.UPDATE_REQUIRED
            c < 0 -> Status.UPDATE_AVAILABLE
            else -> Status.UP_TO_DATE
        }
    }
}
