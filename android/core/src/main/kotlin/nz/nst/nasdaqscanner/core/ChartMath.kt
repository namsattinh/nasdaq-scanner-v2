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
