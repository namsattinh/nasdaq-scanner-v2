package nz.nst.nasdaqscanner.core

import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** Display helpers. Missing values render as an em dash, never as 0. */
object Fmt {
    const val NA = "—"
    val ET: ZoneId = ZoneId.of("America/New_York")
    private val TIME = DateTimeFormatter.ofPattern("dd/MM HH:mm", Locale.ROOT)

    fun num(v: Double?, digits: Int = 2): String = v?.let { String.format(Locale.US, "%,.${digits}f", it) } ?: NA
    fun int(v: Long?): String = v?.let { String.format(Locale.US, "%,d", it) } ?: NA
    fun pct(v: Double?, digits: Int = 2): String = v?.let { String.format(Locale.US, "%+.${digits}f%%", it * 100) } ?: NA
    fun ratio(v: Double?): String = v?.let { String.format(Locale.US, "%.2f×", it) } ?: NA
    fun compact(v: Double?): String = when {
        v == null -> NA
        kotlin.math.abs(v) >= 1e9 -> String.format(Locale.US, "%.2fB", v / 1e9)
        kotlin.math.abs(v) >= 1e6 -> String.format(Locale.US, "%.2fM", v / 1e6)
        kotlin.math.abs(v) >= 1e3 -> String.format(Locale.US, "%.1fK", v / 1e3)
        else -> String.format(Locale.US, "%.0f", v)
    }

    fun parse(iso: String?): Instant? = try { iso?.let { Instant.parse(it) } } catch (e: Exception) { null }

    /** "dd/MM HH:mm ET · dd/MM HH:mm NZ" (market time and the owner's time zone). */
    fun bothZones(iso: String?, local: ZoneId): String {
        val t = parse(iso) ?: return NA
        return "${TIME.format(t.atZone(ET))} ET · ${TIME.format(t.atZone(local))} ${zoneLabel(local)}"
    }

    fun zoneLabel(z: ZoneId): String = if (z.id == "Pacific/Auckland") "NZ" else z.id.substringAfterLast('/')

    /** Data age in whole minutes, or null if unknown. */
    fun ageMinutes(iso: String?, now: Instant = Instant.now()): Long? = parse(iso)?.let { Duration.between(it, now).toMinutes() }

    fun ago(minutes: Long?): String = when {
        minutes == null -> NA
        minutes < 60 -> "$minutes min"
        minutes < 48 * 60 -> "${minutes / 60} h ${minutes % 60} min"
        else -> "${minutes / (24 * 60)} d"
    }
}

/** Plain-language label for the data freshness banner. Delayed SIP is never presented as realtime. */
object Freshness {
    enum class Level { FRESH, DELAYED_OK, STALE, UNKNOWN }

    fun intradayLevel(m: MarketResponse): Level {
        val lag = m.data.intradayLagMinutes ?: return if (m.market.state == "open") Level.UNKNOWN else Level.DELAYED_OK
        return when {
            m.market.state != "open" -> Level.DELAYED_OK
            lag <= m.data.feedDelayMinutes + 20 -> Level.FRESH
            lag <= m.data.feedDelayMinutes + 60 -> Level.DELAYED_OK
            else -> Level.STALE
        }
    }

    fun banner(m: MarketResponse): String {
        val feed = m.data.feed.uppercase()
        val state = when (m.market.state) { "open" -> "Market open"; "pre_open" -> "Pre-market"; else -> "Market closed" }
        return "$state · $feed delayed ≥${m.data.feedDelayMinutes} min · NOT realtime"
    }
}
