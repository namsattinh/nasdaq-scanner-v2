package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import nz.nst.nasdaqscanner.core.ChartMath
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.Freshness
import nz.nst.nasdaqscanner.core.MarketResponse
import nz.nst.nasdaqscanner.core.PriceBar
import nz.nst.nasdaqscanner.core.ResultRow
import java.time.ZoneId

val NZ: ZoneId = ZoneId.of("Pacific/Auckland")

@Composable
fun changeColor(v: Double?): Color {
    val mc = LocalMarketColors.current
    return when { v == null -> MaterialTheme.colorScheme.onSurfaceVariant; v > 0 -> mc.up; v < 0 -> mc.down; else -> mc.neutral }
}

/** Always-visible data status: delayed SIP, never realtime; data age in ET and NZ time. */
@Composable
fun FreshnessBanner(m: MarketResponse?, loading: Boolean) {
    val mc = LocalMarketColors.current
    Surface(color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
            if (m == null) {
                Text(if (loading) "Loading market status…" else "Market status unavailable · data is delayed, NOT realtime",
                    style = MaterialTheme.typography.labelMedium)
            } else {
                val lvl = Freshness.intradayLevel(m)
                val dot = when (lvl) { Freshness.Level.FRESH -> mc.up; Freshness.Level.STALE -> mc.down; else -> mc.warn }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.width(8.dp).height(8.dp).background(dot, RoundedCornerShape(4.dp)))
                    Spacer(Modifier.width(6.dp))
                    Text(Freshness.banner(m), style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
                }
                Text("Daily session ${m.data.latestDailySession ?: Fmt.NA} · intraday data through " +
                        Fmt.bothZones(m.data.latestIntradayDataThrough, NZ) +
                        (m.data.intradayLagMinutes?.let { " (${Fmt.ago(it.toLong())} ago)" } ?: ""),
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
}

/** Loading / offline / error / empty states for a section. Returns true if the caller should render content. */
@Composable
fun StateBox(hasData: Boolean, loading: Boolean, error: String?, offline: Boolean, empty: String, onRetry: () -> Unit): Boolean {
    if (hasData) {
        if (error != null) {
            Text(error, color = if (offline) LocalMarketColors.current.warn else MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
        }
        return true
    }
    Box(Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
        when {
            loading -> CircularProgressIndicator()
            error != null -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Text(if (offline) "You are offline" else "Could not load data", style = MaterialTheme.typography.titleMedium)
                Text(error, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = onRetry) { Text("Retry") }
            }
            else -> Text(empty, textAlign = TextAlign.Center, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
    return false
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SignalFlags(r: ResultRow) {
    val s = r.metrics.signals
    val flags = buildList {
        if (r.candidate) add("Candidate")
        if (s?.breakoutUp == true) add("Breakout ↑")
        if (s?.breakoutDown == true) add("Breakdown ↓")
        if (s?.unusualVolume == true) add("Unusual vol")
        if (s?.gapUp == true) add("Gap up")
        if (s?.gapDown == true) add("Gap down")
        if (s?.consolidating == true) add("Was consolidating")
    }
    if (flags.isEmpty()) return
    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        flags.forEach {
            Surface(shape = RoundedCornerShape(10.dp), color = MaterialTheme.colorScheme.surfaceVariant) {
                Text(it, style = MaterialTheme.typography.labelSmall, modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp))
            }
        }
    }
}

@Composable
fun ScoreBadge(score: Double?) {
    val c = when { score == null -> MaterialTheme.colorScheme.surfaceVariant; score >= 60 -> MaterialTheme.colorScheme.primary
        score >= 40 -> MaterialTheme.colorScheme.secondary; else -> MaterialTheme.colorScheme.surfaceVariant }
    Surface(shape = RoundedCornerShape(8.dp), color = c) {
        Text(score?.let { String.format(java.util.Locale.US, "%.0f", it) } ?: Fmt.NA,
            color = if (score != null && score >= 40) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
            fontWeight = FontWeight.Bold, fontSize = 15.sp,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp))
    }
}

@Composable
fun StockRowCard(r: ResultRow, intraday: Boolean, onClick: () -> Unit) {
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 4.dp).clickable(onClick = onClick),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text((if (intraday) r.rank else r.scoreRank ?: r.rank)?.let { "#$it " } ?: "",
                    color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.labelMedium)
                Text(r.symbol, fontWeight = FontWeight.Bold, fontSize = 18.sp, fontFamily = FontFamily.Monospace)
                Spacer(Modifier.width(8.dp))
                Text(Fmt.num(r.price), style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.width(6.dp))
                val chg = if (intraday) r.metrics.momentum15m else r.changePct
                Text(Fmt.pct(chg), color = changeColor(chg), fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.weight(1f))
                if (!intraday) ScoreBadge(r.score)
            }
            Spacer(Modifier.height(4.dp))
            if (intraday) {
                Text("Slot RVOL ${Fmt.ratio(r.metrics.rvolSlot)} · Spike ${Fmt.ratio(r.metrics.spike)} · vs VWAP ${Fmt.pct(r.metrics.priceVsVwap)}" +
                        " · Pressure (est.) ${Fmt.num(r.metrics.closeLocation)}",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("Bar ${Fmt.bothZones(r.metrics.barTs, NZ)} · ${if (r.eligible == 1) "eligible" else "not eligible"}",
                    style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            } else {
                Text("RVOL ${Fmt.ratio(r.rvol)} · Vol ${Fmt.compact(r.volume?.toDouble())} · CMF ${Fmt.num(r.metrics.cmf20)}" +
                        " · MFI ${Fmt.num(r.metrics.mfi14, 0)} · Pressure (est.) ${Fmt.num(r.metrics.closeLocation)}",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.height(4.dp))
                SignalFlags(r)
            }
        }
    }
}

@Composable
fun MetricLine(label: String, value: String, valueColor: Color = Color.Unspecified, hint: String? = null) {
    Column(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Row {
            Text(label, modifier = Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, color = valueColor, fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace)
        }
        if (hint != null) Text(hint, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** Candlestick + volume chart drawn from ChartMath geometry (no third-party chart library). */
@Composable
fun CandleChart(bars: List<PriceBar>, modifier: Modifier = Modifier) {
    val mc = LocalMarketColors.current
    val grid = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.25f)
    val volColor = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.35f)
    Column(modifier) {
        if (bars.isNotEmpty()) {
            Row {
                Text("H ${Fmt.num(bars.maxOf { it.high })}", style = MaterialTheme.typography.labelSmall)
                Spacer(Modifier.weight(1f))
                Text("L ${Fmt.num(bars.minOf { it.low })}", style = MaterialTheme.typography.labelSmall)
            }
        }
        Canvas(Modifier.fillMaxWidth().height(260.dp)) {
            val l = ChartMath.layout(bars, size.width, size.height) ?: return@Canvas
            drawLine(grid, Offset(0f, l.priceAreaBottom), Offset(size.width, l.priceAreaBottom), 1f)
            l.candles.forEach { c ->
                val col = if (c.up) mc.up else mc.down
                drawLine(col, Offset(c.x, c.wickTop), Offset(c.x, c.wickBottom), strokeWidth = 1.5f)
                drawRect(col, topLeft = Offset(c.x - l.bodyWidth / 2, c.bodyTop), size = Size(l.bodyWidth, c.bodyBottom - c.bodyTop))
                drawRect(volColor, topLeft = Offset(c.x - l.bodyWidth / 2, c.volTop), size = Size(l.bodyWidth, l.height - c.volTop))
            }
        }
        Text("Candles: price (delayed SIP). Grey bars: volume.", style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun SectionTitle(t: String) {
    Text(t, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold,
        modifier = Modifier.padding(top = 12.dp, bottom = 4.dp))
}

@Composable
fun FullScreenCenter(content: @Composable () -> Unit) {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { content() }
}
