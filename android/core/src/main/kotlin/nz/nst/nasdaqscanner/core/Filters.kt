package nz.nst.nasdaqscanner.core

import kotlinx.serialization.Serializable

/** Advanced filters applied on the phone to rows the backend already returned (no extra server load). */
@Serializable
data class ScanFilter(
    val query: String = "",
    val minPrice: Double? = null,
    val maxPrice: Double? = null,
    val minRvol: Double? = null,
    val minScore: Double? = null,
    val minDollarVolume: Double? = null,
    val maxAtrPct: Double? = null,
    val direction: Direction = Direction.ANY,
    val candidatesOnly: Boolean = false,
    val breakoutOnly: Boolean = false,
    val unusualVolumeOnly: Boolean = false,
    val gapOnly: Boolean = false,
    val consolidationOnly: Boolean = false,
    val sort: SortKey = SortKey.SCORE,
) {
    @Serializable enum class Direction { ANY, UP, DOWN }
    @Serializable enum class SortKey { SCORE, RVOL, CHANGE, ABS_CHANGE, VOLUME, PRICE, SYMBOL }

    val activeCount: Int
        get() = listOf(minPrice, maxPrice, minRvol, minScore, minDollarVolume, maxAtrPct).count { it != null } +
            listOf(direction != Direction.ANY, candidatesOnly, breakoutOnly, unusualVolumeOnly, gapOnly,
                consolidationOnly, query.isNotBlank()).count { it }

    /** A row with a missing value never passes a filter on that value (unknown is not "good enough"). */
    fun matches(r: ResultRow): Boolean {
        val s = r.metrics.signals
        if (query.isNotBlank() && !r.symbol.contains(query.trim().uppercase())) return false
        if (minPrice != null && (r.price == null || r.price < minPrice)) return false
        if (maxPrice != null && (r.price == null || r.price > maxPrice)) return false
        if (minRvol != null && (r.rvol == null || r.rvol < minRvol)) return false
        if (minScore != null && (r.score == null || r.score!! < minScore)) return false
        if (minDollarVolume != null && (s?.avg20DollarVolume == null || s.avg20DollarVolume < minDollarVolume)) return false
        if (maxAtrPct != null && (s?.atr14Pct == null || s.atr14Pct > maxAtrPct)) return false
        when (direction) {
            Direction.UP -> if (r.changePct == null || r.changePct <= 0) return false
            Direction.DOWN -> if (r.changePct == null || r.changePct >= 0) return false
            Direction.ANY -> Unit
        }
        if (candidatesOnly && !r.candidate) return false
        if (breakoutOnly && s?.breakoutUp != true && s?.breakoutDown != true) return false
        if (unusualVolumeOnly && s?.unusualVolume != true) return false
        if (gapOnly && s?.gapUp != true && s?.gapDown != true) return false
        if (consolidationOnly && s?.consolidating != true) return false
        return true
    }

    fun apply(rows: List<ResultRow>): List<ResultRow> {
        val kept = rows.filter(::matches)
        // Missing values sort last in every direction; ties broken by symbol for a stable order.
        fun <T : Comparable<T>> desc(sel: (ResultRow) -> T?) =
            compareBy<ResultRow> { sel(it) == null }.thenByDescending { sel(it) }.thenBy { it.symbol }
        val cmp: Comparator<ResultRow> = when (sort) {
            // Same order as the server: scored rows by score, then unscored rows by RVOL (a missing score is not 0).
            SortKey.SCORE -> compareBy<ResultRow> { it.score == null }.thenByDescending { it.score }
                .thenByDescending { it.rvol ?: -1.0 }.thenBy { it.symbol }
            SortKey.RVOL -> desc { it.rvol }
            SortKey.CHANGE -> desc { it.changePct }
            SortKey.ABS_CHANGE -> desc { it.changePct?.let(Math::abs) }
            SortKey.VOLUME -> desc { it.volume }
            SortKey.PRICE -> desc { it.price }
            SortKey.SYMBOL -> compareBy { it.symbol }
        }
        return kept.sortedWith(cmp)
    }
}

/** A user-named, saved filter (stored on the phone only). */
@Serializable
data class FilterPreset(val name: String, val filter: ScanFilter)
