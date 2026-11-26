@file:OptIn(ExperimentalMaterial3Api::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.AlertRules
import nz.nst.nasdaqscanner.core.Severity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.FilterChip
import androidx.compose.ui.draw.clip
import nz.nst.nasdaqscanner.core.Fmt

@Composable
fun WatchlistScreen(vm: AppViewModel) {
    val st by vm.watchlist.collectAsState()
    var sym by remember { mutableStateOf("") }
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.watchList) {
            item {
                Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                    OutlinedTextField(sym, { sym = it.uppercase().filter(Char::isLetter).take(5) }, label = { Text("Add symbol") },
                        singleLine = true, modifier = Modifier.weight(1f),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
                    Spacer(Modifier.width(8.dp))
                    Button(onClick = { vm.addWatch(sym); sym = "" }, enabled = sym.isNotEmpty()) { Text("Add") }
                }
            }
            item { StateBox(!st.data.isNullOrEmpty(), st.loading, st.error, st.offline, "Your watchlist is empty.") { vm.refreshNow() } }
            items(st.data.orEmpty(), key = { it.symbol }) { w ->
                Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).clickable { vm.openDetail(w.symbol) },
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                    Row(Modifier.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(w.symbol, style = MaterialTheme.typography.titleMedium)
                            Text(w.name ?: "", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                            if (w.note.isNotBlank()) Text(w.note, style = MaterialTheme.typography.labelSmall)
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            FlashText("W|${w.symbol}|price", Fmt.num(w.lastClose), fontWeight = FontWeight.SemiBold)
                            Text("close ${w.lastSession ?: Fmt.NA}", style = MaterialTheme.typography.labelSmall)
                        }
                        IconButton(onClick = { vm.removeWatch(w.symbol) }) { Icon(Icons.Filled.Delete, "Remove ${w.symbol}") }
                    }
                }
            }
        }
    }
}

@Composable
fun severityColor(sev: Severity) = when (sev) {
    Severity.CRITICAL -> MaterialTheme.colorScheme.error
    Severity.WARNING -> LocalMarketColors.current.warn
    Severity.INFO -> MaterialTheme.colorScheme.primary
}

/** Alert center: severity, read/unread, filters, mark all read; tap opens the stock and marks it read. */
@OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
@Composable
fun AlertsScreen(vm: AppViewModel) {
    val st by vm.alerts.collectAsState()
    val showSup by vm.showSuppressed.collectAsState()
    val read by vm.readState.collectAsState()
    val sevF by vm.severityFilter.collectAsState()
    val unreadOnly by vm.unreadOnly.collectAsState()
    val settings by vm.alertSettings.collectAsState()
    val all = st.data.orEmpty()
    val shown = all.filter { (sevF == null || AlertRules.severity(it) == sevF) && (!unreadOnly || !read.isRead(it.id)) }
    PullToRefreshBox(isRefreshing = st.loading && st.data != null, onRefresh = { vm.refreshNow() }) {
        LazyColumn(Modifier.fillMaxSize(), state = vm.alertList) {
            item {
                Column(Modifier.padding(horizontal = 12.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("Alert center · ${read.unread(all)} unread", style = MaterialTheme.typography.titleMedium)
                            Text("Generated by the server from delayed SIP data — not realtime.", style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        TextButton(onClick = { vm.markAllRead() }, enabled = read.unread(all) > 0) { Text("Mark all read") }
                    }
                    androidx.compose.foundation.layout.FlowRow(horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(6.dp)) {
                        FilterChip(sevF == null, { vm.setSeverityFilter(null) }, { Text("All") })
                        Severity.entries.reversed().forEach { sv ->
                            val n = all.count { AlertRules.severity(it) == sv }
                            FilterChip(sevF == sv, { vm.setSeverityFilter(if (sevF == sv) null else sv) }, { Text("${sv.label} ($n)") })
                        }
                        FilterChip(unreadOnly, { vm.setUnreadOnly(!unreadOnly) }, { Text("Unread") })
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (settings.notificationsEnabled) "Notifications on (Settings → Monitoring & alerts)" else "Notifications off — turn on in Settings",
                            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                        Text("Show hidden", style = MaterialTheme.typography.labelMedium)
                        Switch(checked = showSup, onCheckedChange = { vm.toggleSuppressed() })
                    }
                }
            }
            item { StateBox(shown.isNotEmpty(), st.loading, st.error, st.offline,
                if (all.isEmpty()) "No alerts." else "No alerts match the filter.") { vm.refreshNow() } }
            items(shown, key = { it.id }) { a -> AlertCard(a, vm, read.isRead(a.id)) }
        }
    }
}

@Composable
fun AlertCard(a: Alert, vm: AppViewModel, isRead: Boolean = true) {
    val sev = AlertRules.severity(a)
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).clickable { vm.markRead(a.id); vm.openDetail(a.symbol) },
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (!isRead) { Box(Modifier.size(8.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary)); Spacer(Modifier.width(6.dp)) }
                Text(a.symbol, style = MaterialTheme.typography.titleMedium, fontWeight = if (isRead) FontWeight.Normal else FontWeight.Bold)
                Spacer(Modifier.width(8.dp))
                Badge(sev.label, color = severityColor(sev).copy(alpha = 0.18f), textColor = severityColor(sev))
                Spacer(Modifier.width(4.dp))
                Badge(a.kind.replace('_', ' '))
                if (a.quality != "normal") { Spacer(Modifier.width(4.dp)); Badge(a.quality.replace('_', ' ')) }
                Spacer(Modifier.weight(1f))
                TextButton(onClick = { vm.setSuppressed(a, !a.suppressed) }) { Text(if (a.suppressed) "Unhide" else "Hide") }
            }
            val r = AlertRules.rvolSlot(a)
            Text("${Fmt.bothZones(a.createdAt, NZ)} · ${if (a.kind == "intraday_volume") "slot RVOL ${Fmt.ratio(r)}" else "score ${Fmt.num(a.score)}"} · ${a.feed.uppercase()} delayed",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            val lat = a.details?.get("detect_latency_s")?.toString()?.toLongOrNull()
            if (lat != null) Text("Detected ${lat / 60} min after the 5-min bar closed (delayed SIP + scan cadence)",
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            val reason = a.details?.get("suppressed_reason")?.toString()?.trim('"')
            if (a.suppressed && reason != null) Text(reason, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
fun SearchDialog(vm: AppViewModel, onClose: () -> Unit) {
    var q by remember { mutableStateOf("") }
    val res by vm.searchResults.collectAsState()
    AlertDialog(onDismissRequest = onClose, confirmButton = { TextButton(onClick = onClose) { Text("Close") } },
        title = { Text("Search stocks") },
        text = {
            Column {
                OutlinedTextField(q, { q = it; vm.search(it) }, singleLine = true, label = { Text("Symbol or company name") },
                    modifier = Modifier.fillMaxWidth())
                Box(Modifier.height(320.dp)) {
                    LazyColumn {
                        if (res.loading) item { Text("Searching…", Modifier.padding(8.dp)) }
                        res.error?.let { e -> item { Text(e, color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(8.dp)) } }
                        items(res.data.orEmpty(), key = { it.symbol }) { s ->
                            Column(Modifier.fillMaxWidth().clickable { onClose(); vm.openDetail(s.symbol) }.padding(vertical = 6.dp)) {
                                Text(s.symbol + if (s.active == 0) "  (archived)" else "", fontWeight = FontWeight.Bold)
                                Text(s.name ?: "", style = MaterialTheme.typography.labelSmall, maxLines = 1)
                            }
                            HorizontalDivider()
                        }
                    }
                }
            }
        })
}
