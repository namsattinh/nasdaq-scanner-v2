package nz.nst.nasdaqscanner.core

/** Pure geometry for the candlestick + volume chart (unit-tested; the Compose canvas only draws it). */
data class Candle(
    val x: Float,          // centre, px
    val bodyTop: Float,
    val bodyBottom: Float,
    val wickTop: Float,
    val wickBottom: Float,
    val volTop: Float,
    val up: Boolean,
)

data class ChartLayout(
    val candles: List<Candle>,
    val bodyWidth: Float,
    val priceMax: Double,
    val priceMin: Double,
    val volumeMax: Long,
    val priceAreaBottom: Float,
    val volumeAreaTop: Float,
    val height: Float,
)

object ChartMath {
    /** priceFraction of the height is the price pane; the rest (minus a gap) the volume pane. */
    fun layout(bars: List<PriceBar>, width: Float, height: Float, priceFraction: Float = 0.72f, gap: Float = 8f): ChartLayout? {
        if (bars.isEmpty() || width <= 0f || height <= 0f) return null
        val hi = bars.maxOf { it.high }
        val lo = bars.minOf { it.low }
        val vmax = bars.maxOf { it.volume }.coerceAtLeast(1)
        val priceBottom = height * priceFraction
        val volTop = priceBottom + gap
        val volH = (height - volTop).coerceAtLeast(1f)
        val step = width / bars.size
        val bodyW = (step * 0.7f).coerceAtLeast(1f)
        val pad = 4f
        fun y(p: Double): Float = if (hi == lo) priceBottom / 2 else
            (pad + (hi - p) / (hi - lo) * (priceBottom - 2 * pad)).toFloat()
        val candles = bars.mapIndexed { i, b ->
            val x = step * i + step / 2
            val up = b.close >= b.open
            val top = y(maxOf(b.open, b.close))
            var bottom = y(minOf(b.open, b.close))
            if (bottom - top < 1f) bottom = top + 1f      // doji: keep a visible 1 px body
            Candle(x, top, bottom, y(b.high), y(b.low), height - (b.volume.toFloat() / vmax) * volH, up)
        }
        return ChartLayout(candles, bodyW, hi, lo, vmax, priceBottom, volTop, height)
    }
}

/**
 * Visible window of the chart for zoom / pan: bars [start, start + count) of [total].
 * Always clamped: at least [MIN_BARS] bars (or all if fewer), never past either end.
 */
data class Viewport(val start: Int, val count: Int, val total: Int) {
    val end: Int get() = start + count

    fun zoom(factor: Float, focusFraction: Float = 0.5f): Viewport {
        if (factor <= 0f || total == 0) return this
        val newCount = (count / factor).toInt().coerceIn(minOf(MIN_BARS, total), total)
        val focusIdx = start + count * focusFraction.coerceIn(0f, 1f)
        val newStart = (focusIdx - newCount * focusFraction.coerceIn(0f, 1f)).toInt()
        return of(newStart, newCount, total)
    }

    fun pan(deltaBars: Int): Viewport = of(start + deltaBars, count, total)

    /** Absolute bar index under x (px) in a chart of [width] px showing this window; null outside. */
    fun indexAt(x: Float, width: Float): Int? {
        if (width <= 0f || count == 0 || x < 0f || x > width) return null
        return (start + (x / (width / count)).toInt()).coerceIn(start, end - 1)
    }

    companion object {
        const val MIN_BARS = 10
        const val DEFAULT_BARS = 120
        fun of(start: Int, count: Int, total: Int): Viewport {
            val c = count.coerceIn(minOf(MIN_BARS, total).coerceAtLeast(0), total.coerceAtLeast(0))
            return Viewport(start.coerceIn(0, (total - c).coerceAtLeast(0)), c, total)
        }
        /** Latest bars first: the right edge shows the newest bar. */
        fun initial(total: Int, visible: Int = DEFAULT_BARS) = of(total - visible, visible, total)
    }
}

object Overlays {
    /** Simple moving average of closes; null until [n] closes exist (never padded with fake values). */
    fun sma(closes: List<Double>, n: Int = 20): List<Double?> {
        val out = ArrayList<Double?>(closes.size); var sum = 0.0
        for (i in closes.indices) {
            sum += closes[i]
            if (i >= n) sum -= closes[i - n]
            out.add(if (i >= n - 1) sum / n else null)
        }
        return out
    }

    /**
     * Session VWAP for intraday bars: running Σ(p × volume) / Σ volume, reset at each session date, where p is the
     * bar's feed VWAP when present, else its typical price (H+L+C)/3 — the same rule as the backend (v0.11.0).
     * Zero-volume bars add nothing; before the first bar with volume in a session → null.
     */
    fun sessionVwap(bars: List<PriceBar>): List<Double?> {
        val out = ArrayList<Double?>(bars.size)
        var session: String? = null; var pv = 0.0; var vol = 0.0
        for (b in bars) {
            val s = b.sessionDate ?: b.ts.take(10)
            if (s != session) { session = s; pv = 0.0; vol = 0.0 }
            if (b.volume > 0) {
                val p = b.vwap ?: ((b.high + b.low + b.close) / 3)
                pv += p * b.volume; vol += b.volume
            }
            out.add(if (vol > 0) pv / vol else null)
        }
        return out
    }
}
