@file:OptIn(ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.ChartMath
import nz.nst.nasdaqscanner.core.Overlays
import nz.nst.nasdaqscanner.core.Viewport
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.ui.text.drawText
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.material3.TextButton
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChange
import kotlin.math.abs
import nz.nst.nasdaqscanner.core.Connection
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.FlashTracker
import nz.nst.nasdaqscanner.core.Freshness
import nz.nst.nasdaqscanner.core.MarketResponse
import nz.nst.nasdaqscanner.core.PriceBar
import java.time.ZoneId

val NZ: ZoneId = ZoneId.of("Pacific/Auckland")

/** Flash settings + the latest set of changed cells, provided once at the root. */
data class FlashConfig(val event: FlashEvent = FlashEvent(), val enabled: Boolean = true, val durationMs: Int = 600)
val LocalFlash = compositionLocalOf { FlashConfig() }

@Composable
fun changeColor(v: Double?): Color {
    val mc = LocalMarketColors.current
    return when { v == null -> MaterialTheme.colorScheme.onSurfaceVariant; v > 0 -> mc.up; v < 0 -> mc.down; else -> mc.neutral }
}

/** "▲ +1.23%" / "▼ -0.50%" / "— 0.00%": direction is shown by symbol as well as colour (accessibility). */
fun arrowPct(v: Double?, digits: Int = 2): String = when {
    v == null -> Fmt.NA
    v > 0 -> "▲ " + Fmt.pct(v, digits)
    v < 0 -> "▼ " + Fmt.pct(v, digits)
    else -> "■ " + Fmt.pct(v, digits)
}

/**
 * Smart Value Flash cell: when THIS cell's value moved in the last refresh, its background flashes
 * green (up) or red (down) and fades out over the configured duration (~600 ms). Keyed by
 * symbol+metric, so sorting, filtering, scrolling or switching tabs never flash, and a flash is
 * never replayed after its time window has passed.
 */
@Composable
fun FlashText(
    flashKey: String?, text: String, color: Color = Color.Unspecified,
    style: TextStyle = MaterialTheme.typography.bodyMedium, fontWeight: FontWeight? = null,
    modifier: Modifier = Modifier, textAlign: TextAlign? = null,
) {
    val cfg = LocalFlash.current
    val mc = LocalMarketColors.current
    val dir = flashKey?.let { cfg.event.dirs[it] }
    val alpha = remember { Animatable(0f) }
    LaunchedEffect(cfg.event.stampMs, dir) {
        val age = System.currentTimeMillis() - cfg.event.stampMs
        if (dir != null && cfg.enabled && age < cfg.durationMs) {
            alpha.snapTo(0.45f)
            alpha.animateTo(0f, tween(durationMillis = (cfg.durationMs - age).toInt().coerceAtLeast(100), easing = FastOutSlowInEasing))
        }
    }
    val bg = when (dir) { FlashTracker.Dir.UP -> mc.up; FlashTracker.Dir.DOWN -> mc.down; null -> Color.Transparent }
    Text(text, color = color, style = style, fontWeight = fontWeight, textAlign = textAlign,
        modifier = modifier.clip(RoundedCornerShape(4.dp)).background(bg.copy(alpha = alpha.value)).padding(horizontal = 3.dp))
}

/** Always-visible data status bar. Never presents delayed data as realtime. */
@Composable
fun DataStatusBar(m: MarketResponse?, connection: Connection, nextInSeconds: Long?, autoRefresh: Boolean) {
    val mc = LocalMarketColors.current
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
        Row(Modifier.padding(horizontal = 12.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
            ConnectionDot(connection)
            Spacer(Modifier.width(6.dp))
            val state = when (m?.market?.state) { "open" -> "Open"; "pre_open" -> "Pre-open"; null -> "…"; else -> when (m?.market?.dayType) {
                "holiday" -> "Holiday"; "weekend" -> "Weekend"; else -> "Closed" } }
            Text("$state · ${(m?.data?.feed ?: "sip").uppercase()} Delayed — NOT Realtime",
                style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f))
            Text(when {
                !autoRefresh -> "Auto off"
                nextInSeconds == null -> ""
                else -> "↻ ${nextInSeconds.coerceAtLeast(0)}s"
            }, style = MaterialTheme.typography.labelMedium, color = if (connection == Connection.CONNECTED) MaterialTheme.colorScheme.onSurfaceVariant else mc.warn)
        }
    }
}

@Composable
fun ConnectionDot(c: Connection) {
    val mc = LocalMarketColors.current
    val (color, label) = when (c) {
        Connection.CONNECTED -> mc.up to "Connected"
        Connection.RECONNECTING -> mc.warn to "Reconnecting"
        Connection.OFFLINE -> mc.down to "Offline"
        Connection.UNAUTHORIZED -> mc.down to "Signed out"
        Connection.UNKNOWN -> mc.neutral to "Connecting"
    }
    Box(Modifier.size(9.dp).clip(CircleShape).background(color).semantics { contentDescription = "Connection: $label" })
}

fun connectionLabel(c: Connection) = when (c) {
    Connection.CONNECTED -> "Connected"; Connection.RECONNECTING -> "Reconnecting (retrying with backoff)"
    Connection.OFFLINE -> "Offline"; Connection.UNAUTHORIZED -> "Signed out"; Connection.UNKNOWN -> "Connecting…"
}

/** Grey placeholder rows while the first load is in progress (skeleton loader). */
@Composable
fun SkeletonList(rows: Int = 6) {
    val t = rememberInfiniteTransition(label = "skeleton")
    val a by t.animateFloat(0.35f, 0.7f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "pulse")
    Column(Modifier.fillMaxWidth().padding(10.dp)) {
        repeat(rows) {
            Box(Modifier.fillMaxWidth().height(58.dp).padding(vertical = 4.dp).clip(RoundedCornerShape(10.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant.copy(alpha = a)))
        }
    }
}

/** Loading / offline / error / empty states. Returns true when the caller should render its content. */
@Composable
fun StateBox(hasData: Boolean, loading: Boolean, error: String?, offline: Boolean, empty: String, onRetry: () -> Unit): Boolean {
    if (hasData) {
        if (error != null) {
            Text(error, color = if (offline) LocalMarketColors.current.warn else MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
        }
        return true
    }
    when {
        loading -> SkeletonList(4)
        error != null -> Column(Modifier.fillMaxWidth().padding(28.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(if (offline) "You are offline" else "Could not load data", style = MaterialTheme.typography.titleMedium)
            Text(error, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            OutlinedButton(onClick = onRetry) { Text("Retry") }
        }
        else -> Text(empty, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.fillMaxWidth().padding(28.dp))
    }
    return false
}

@Composable
fun SectionCard(title: String, action: (@Composable () -> Unit)? = null, content: @Composable () -> Unit) {
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 5.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(12.dp)) {
            if (action == null) Text(title, style = MaterialTheme.typography.titleSmall)
            else AdaptiveRow(start = { Text(title, style = MaterialTheme.typography.titleSmall) }, end = { action() })
            Spacer(Modifier.height(6.dp))
            content()
        }
    }
}

@Composable
fun Badge(text: String, color: Color = MaterialTheme.colorScheme.surfaceVariant, textColor: Color = MaterialTheme.colorScheme.onSurface) {
    Surface(shape = RoundedCornerShape(6.dp), color = color) {
        Text(text, style = MaterialTheme.typography.labelSmall, color = textColor, fontWeight = FontWeight.Medium,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp))
    }
}

@Composable
fun BadgeRow(items: List<String>) {
    if (items.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        items.forEach { Badge(it) }
    }
}

@Composable
fun ScoreBadge(score: Double?, flashKey: String? = null) {
    val c = when { score == null -> MaterialTheme.colorScheme.surfaceVariant; score >= 60 -> MaterialTheme.colorScheme.primary
        score >= 40 -> MaterialTheme.colorScheme.primaryContainer; else -> MaterialTheme.colorScheme.surfaceVariant }
    Surface(shape = RoundedCornerShape(8.dp), color = c) {
        FlashText(flashKey, score?.let { String.format(java.util.Locale.US, "%.0f", it) } ?: Fmt.NA,
            color = if (score != null && score >= 60) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
            fontWeight = FontWeight.Bold, style = MaterialTheme.typography.titleSmall,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 3.dp))
    }
}

/**
 * A row with a flexible [start] part and a [end] part (value, button, switch…). When both fit, they sit side by side;
 * when the [end] part would leave [start] too narrow (large phone font, long Vietnamese text), [end] moves to its own
 * line below instead of squeezing [start] into a column of single letters (owner report 2026-12-09).
 */
@Composable
fun AdaptiveRow(
    modifier: Modifier = Modifier,
    gap: androidx.compose.ui.unit.Dp = 8.dp,
    minStartFraction: Float = 0.45f,
    stackedEndAlign: Alignment.Horizontal = Alignment.End,
    start: @Composable () -> Unit,
    end: @Composable () -> Unit,
) {
    androidx.compose.ui.layout.Layout(
        content = { Box { start() }; Box { end() } },
        modifier = modifier.fillMaxWidth(),
    ) { ms, c ->
        val sM = ms[0]; val eM = ms[1]
        val w = if (c.hasBoundedWidth) c.maxWidth else (sM.maxIntrinsicWidth(c.maxHeight) + eM.maxIntrinsicWidth(c.maxHeight))
        val g = gap.roundToPx()
        val endFull = minOf(eM.maxIntrinsicWidth(androidx.compose.ui.unit.Constraints.Infinity), w)
        val startFull = sM.maxIntrinsicWidth(androidx.compose.ui.unit.Constraints.Infinity)
        val startWord = sM.minIntrinsicWidth(androidx.compose.ui.unit.Constraints.Infinity)
        val avail = w - endFull - g
        val need = minOf(startFull, maxOf(startWord, (w * minStartFraction).toInt()))
        val loose = androidx.compose.ui.unit.Constraints(maxWidth = w)
        if (avail >= need && avail > 0) {
            val e = eM.measure(androidx.compose.ui.unit.Constraints(maxWidth = endFull))
            val s = sM.measure(androidx.compose.ui.unit.Constraints(maxWidth = avail))
            val h = maxOf(s.height, e.height)
            layout(w, h) {
                s.placeRelative(0, (h - s.height) / 2)
                e.placeRelative(w - e.width, (h - e.height) / 2)
            }
        } else {
            val s = sM.measure(loose); val e = eM.measure(loose)
            layout(w, s.height + e.height) {
                s.placeRelative(0, 0)
                e.placeRelative(stackedEndAlign.align(e.width, w, layoutDirection), s.height)
            }
        }
    }
}

@Composable
fun MetricLine(label: String, value: String, valueColor: Color = Color.Unspecified, hint: String? = null) {
    Column(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        AdaptiveRow(minStartFraction = 0.3f, start = {
            Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium)
        }, end = {
            Text(value, color = valueColor, fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.bodyMedium,
                textAlign = TextAlign.End)
        })
        if (hint != null) Text(hint, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun SectionTitle(t: String) {
    Text(t, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 12.dp, bottom = 4.dp))
}

/** Candlestick + volume chart from ChartMath geometry, with an SMA20 line (no third-party chart library). */
/**
 * Interactive candlestick + volume chart.
 *  - one-finger horizontal drag scrubs: the crosshair follows the finger and the bar's time, OHLC, change, volume,
 *    SMA/VWAP are shown above, with price and time tags on the chart (owner request 2026-12-06);
 *  - two fingers: pinch to zoom and drag to pan; buttons ◀ ▶ + − Reset; tap sets / clears the crosshair;
 *  - vertical drags are left to the page scroll (the chart never traps scrolling);
 *  - overlays: SMA20 of closes, session VWAP (intraday only; from the bars' own vwap, null when missing).
 */
@Composable
fun CandleChart(bars: List<PriceBar>, modifier: Modifier = Modifier, intraday: Boolean = false) {
    val mc = LocalMarketColors.current
    val grid = MaterialTheme.colorScheme.outline
    val volColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.35f)
    val smaColor = mc.warn
    val vwapColor = MaterialTheme.colorScheme.tertiary
    val crossColor = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.6f)
    var vp by remember(bars.size, bars.firstOrNull()?.ts) { mutableStateOf(Viewport.initial(bars.size)) }
    var cross by remember(bars.size, bars.firstOrNull()?.ts) { mutableStateOf<Int?>(null) }
    var panAcc by remember { mutableFloatStateOf(0f) }
    val sma = remember(bars) { Overlays.sma(bars.map { it.close }, 20) }
    val vwap = remember(bars, intraday) { if (intraday) Overlays.sessionVwap(bars) else emptyList() }
    val vpState = rememberUpdatedState(vp); val crossState = rememberUpdatedState(cross)
    val measurer = androidx.compose.ui.text.rememberTextMeasurer()
    val tagBg = MaterialTheme.colorScheme.inverseSurface
    val tagFg = MaterialTheme.colorScheme.inverseOnSurface
    val tagStyle = MaterialTheme.typography.labelSmall.copy(color = tagFg)
    Column(modifier) {
        if (bars.isEmpty()) return@Column
        val window = bars.subList(vp.start, vp.end)
        val sel = cross?.let { bars.getOrNull(it) }
        if (sel != null) {
            val i = cross!!
            val prev = bars.getOrNull(i - 1)?.close
            val chg = if (prev != null && prev > 0) (sel.close / prev - 1) * 100 else null
            Text("${if (intraday) Fmt.bothZones(sel.ts, NZ) else sel.sessionDate ?: sel.ts.take(10)}",
                style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
            Text("O ${Fmt.num(sel.open)} H ${Fmt.num(sel.high)} L ${Fmt.num(sel.low)} C ${Fmt.num(sel.close)}" +
                    (if (chg != null) " (" + (if (chg >= 0) "+" else "") + String.format(java.util.Locale.US, "%.2f", chg) + "%)" else "") +
                    " · Vol ${Fmt.compact(sel.volume.toDouble())}" +
                    " · SMA20 ${Fmt.num(sma.getOrNull(i))}" + (if (intraday) " · VWAP ${Fmt.num(vwap.getOrNull(i))}" else ""),
                style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.SemiBold)
        } else Row {
            Text("H ${Fmt.num(window.maxOf { it.high })}", style = MaterialTheme.typography.labelSmall)
            Spacer(Modifier.weight(1f))
            Text("— SMA20", style = MaterialTheme.typography.labelSmall, color = smaColor)
            if (intraday) { Spacer(Modifier.width(8.dp)); Text("— VWAP", style = MaterialTheme.typography.labelSmall, color = vwapColor) }
            Spacer(Modifier.weight(1f))
            Text("L ${Fmt.num(window.minOf { it.low })}", style = MaterialTheme.typography.labelSmall)
        }
        Canvas(Modifier.fillMaxWidth().height(260.dp)
            .semantics { contentDescription = "Candlestick and volume chart, ${vp.count} of ${bars.size} bars. Drag to read each bar, two fingers to zoom and pan." }
            .pointerInput(bars.size) {
                detectTapGestures { pos ->
                    val idx = vpState.value.indexAt(pos.x, size.width.toFloat())
                    cross = if (crossState.value != null && crossState.value == idx) null else idx
                }
            }
            .pointerInput(bars.size) {
                awaitEachGesture {
                    awaitFirstDown(requireUnconsumed = false)
                    var decided = false; var horizontal = false; var acc = Offset.Zero
                    do {
                        val ev = awaitPointerEvent()
                        val pressed = ev.changes.filter { it.pressed }
                        if (pressed.size >= 2) {
                            val z = ev.calculateZoom()
                            if (z != 1f) {
                                val c = ev.calculateCentroid(useCurrent = true)
                                vp = vpState.value.zoom(z, (c.x / size.width).coerceIn(0f, 1f))
                            }
                            val panX = ev.calculatePan().x                       // two-finger drag pans
                            if (panX != 0f) {
                                val v = vpState.value
                                panAcc -= panX / (size.width.toFloat() / v.count)
                                val whole = panAcc.toInt()
                                if (whole != 0) { vp = v.pan(whole); panAcc -= whole }
                            }
                            decided = true; horizontal = true
                            ev.changes.forEach { it.consume() }
                        } else if (pressed.size == 1) {
                            val ch = pressed[0]; val d = ch.positionChange()
                            if (!decided) {
                                acc += d
                                if (acc.getDistance() > viewConfiguration.touchSlop) { decided = true; horizontal = abs(acc.x) > abs(acc.y) }
                            }
                            if (decided && horizontal) {
                                // one-finger drag: the crosshair follows the finger (scrub)
                                cross = vpState.value.indexAt(ch.position.x.coerceIn(0f, size.width.toFloat()), size.width.toFloat())
                                ch.consume()
                            }
                        }
                    } while (ev.changes.any { it.pressed })
                }
            }) {
            val l = ChartMath.layout(window, size.width, size.height) ?: return@Canvas
            drawLine(grid, Offset(0f, l.priceAreaBottom), Offset(size.width, l.priceAreaBottom), 1f)
            l.candles.forEach { c ->
                val col = if (c.up) mc.up else mc.down
                drawLine(col, Offset(c.x, c.wickTop), Offset(c.x, c.wickBottom), strokeWidth = 1.5f)
                drawRect(col, topLeft = Offset(c.x - l.bodyWidth / 2, c.bodyTop), size = Size(l.bodyWidth, c.bodyBottom - c.bodyTop))
                drawRect(volColor, topLeft = Offset(c.x - l.bodyWidth / 2, c.volTop), size = Size(l.bodyWidth, l.height - c.volTop))
            }
            val range = (l.priceMax - l.priceMin).takeIf { it > 0 }
            fun y(p: Double) = if (range == null) l.priceAreaBottom / 2 else (4f + ((l.priceMax - p) / range) * (l.priceAreaBottom - 8f)).toFloat()
            fun line(values: List<Double?>, color: Color) {
                var prev: Offset? = null
                for (k in l.candles.indices) {
                    val v = values.getOrNull(vp.start + k)
                    if (v == null || v > l.priceMax || v < l.priceMin) { prev = null; continue }   // never draw outside the pane
                    val pt = Offset(l.candles[k].x, y(v))
                    prev?.let { drawLine(color, it, pt, strokeWidth = 2f) }
                    prev = pt
                }
            }
            line(sma, smaColor)
            if (intraday) line(vwap, vwapColor)
            cross?.let { i ->
                val k = i - vp.start
                if (k in l.candles.indices) {
                    val c = l.candles[k]
                    drawLine(crossColor, Offset(c.x, 0f), Offset(c.x, size.height), 1f)
                    val cy = y(bars[i].close)
                    drawLine(crossColor, Offset(0f, cy), Offset(size.width, cy), 1f)
                    // price tag at the right edge, time tag at the bottom (kept inside the chart)
                    val pt = measurer.measure(Fmt.num(bars[i].close), tagStyle)
                    val py = (cy - pt.size.height / 2f).coerceIn(0f, size.height - pt.size.height)
                    val px = size.width - pt.size.width - 8f
                    drawRect(tagBg, Offset(px - 4f, py - 2f), Size(pt.size.width + 8f, pt.size.height + 4f))
                    drawText(pt, topLeft = Offset(px, py))
                    val label = if (intraday) Fmt.parse(bars[i].ts)?.let { t ->
                            java.time.format.DateTimeFormatter.ofPattern("dd/MM HH:mm")
                                .withZone(java.time.ZoneId.of("America/New_York")).format(t) + " ET" } ?: bars[i].ts.take(16)
                        else bars[i].sessionDate ?: bars[i].ts.take(10)
                    val tt = measurer.measure(label, tagStyle)
                    val tx = (c.x - tt.size.width / 2f).coerceIn(0f, size.width - tt.size.width)
                    val ty = size.height - tt.size.height - 2f
                    drawRect(tagBg, Offset(tx - 4f, ty - 2f), Size(tt.size.width + 8f, tt.size.height + 4f))
                    drawText(tt, topLeft = Offset(tx, ty))
                }
            }
        }
        AdaptiveRow(minStartFraction = 0.35f, start = {
            Text("${vp.count}/${bars.size} bars · delayed SIP", style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        }) { Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = { vp = vp.pan(-maxOf(1, vp.count / 4)) }) { Text("◀") }
            TextButton(onClick = { vp = vp.pan(maxOf(1, vp.count / 4)) }) { Text("▶") }
            TextButton(onClick = { vp = vp.zoom(1.5f, 1f) }) { Text("+") }
            TextButton(onClick = { vp = vp.zoom(1 / 1.5f, 1f) }) { Text("−") }
            TextButton(onClick = { vp = Viewport.initial(bars.size); cross = null }) { Text("Reset") }
        } }
    }
}

@Composable
fun FullScreenCenter(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { content() }
}

@Composable
fun Spinner() = CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)

/** Brand logo drawn in Compose (same mark as the launcher icon). */
@Composable
fun BrandLogo(sizeDp: Int = 72) {
    val blue = Brand.Blue
    Canvas(Modifier.size(sizeDp.dp).clip(RoundedCornerShape((sizeDp / 4).dp)).background(Brand.Navy)) {
        val s = size.width / 108f
        fun r(x: Float, y: Float, w: Float, h: Float, c: Color) = drawRect(c, Offset(x * s, y * s), Size(w * s, h * s))
        r(38f, 62f, 6f, 10f, Color(0xFF7FB2FF)); r(47f, 55f, 6f, 17f, Color(0xFF9EC5FF)); r(56f, 46f, 6f, 26f, Color.White)
        drawCircle(Color.White, radius = 20f * s, center = Offset(51f * s, 58f * s), style = androidx.compose.ui.graphics.drawscope.Stroke(4f * s))
        drawLine(blue, Offset(66f * s, 73f * s), Offset(76f * s, 83f * s), strokeWidth = 6f * s, cap = androidx.compose.ui.graphics.StrokeCap.Round)
        drawLine(blue, Offset(34f * s, 50f * s), Offset(68f * s, 50f * s), strokeWidth = 2f * s, cap = androidx.compose.ui.graphics.StrokeCap.Round)
    }
}

@Composable
fun FreshnessLine(label: String, iso: String?) {
    MetricLine(label, Fmt.bothZones(iso, NZ))
}

@Suppress("unused")
private fun levelColor(level: Freshness.Level, mc: MarketColors) = when (level) {
    Freshness.Level.FRESH -> mc.up; Freshness.Level.STALE -> mc.down; else -> mc.warn
}
