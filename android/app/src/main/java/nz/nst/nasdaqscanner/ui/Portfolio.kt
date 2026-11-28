@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Tab as MTab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.NewTransaction
import nz.nst.nasdaqscanner.core.Position
import nz.nst.nasdaqscanner.core.Symbols
import java.time.LocalDate

/** Portfolio tab: Holdings (Sharesies CSV import or manual entry) and the Watchlist. The watchlist is never holdings. */
@Composable
fun PortfolioScreen(vm: AppViewModel) {
    var sub by rememberSaveable { mutableStateOf(0) }
    Column(Modifier.fillMaxSize()) {
        TabRow(selectedTabIndex = sub) {
            MTab(sub == 0, { sub = 0 }, text = { Text("Holdings", maxLines = 1) })
            MTab(sub == 1, { sub = 1 }, text = { Text("Watchlist", maxLines = 1) })
        }
        if (sub == 0) HoldingsScreen(vm) else WatchlistScreen(vm)
    }
}

@Composable
fun HoldingsScreen(vm: AppViewModel) {
    val st by vm.portfolio.collectAsState()
    val tx by vm.transactions.collectAsState()
    val msg by vm.portfolioMessage.collectAsState()
    val preview by vm.importResult.collectAsState()
    val imps by vm.imports.collectAsState()
    var confirmRollback by remember { mutableStateOf<Long?>(null) }
    var adding by remember { mutableStateOf(false) }
    var showTx by rememberSaveable { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf<Long?>(null) }
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val mc = LocalMarketColors.current
    // Storage Access Framework picker: the app reads only the file the owner chooses (no storage permission).
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) scope.launch {
            val text = withContext(Dispatchers.IO) {
                runCatching { ctx.contentResolver.openInputStream(uri)?.use { s -> s.readBytes().take(2_000_001).toByteArray().decodeToString() } }.getOrNull()
            }
            if (text == null) vm.portfolioMessage.value = "Could not read the file" else vm.previewCsv(text)
        }
    }
    val p = st.data
    PullToRefreshBox(isRefreshing = vm.manualRefreshing.collectAsState().value, onRefresh = { vm.refreshNow(); vm.refreshTransactions() }) {
        LazyColumn(Modifier.fillMaxSize()) {
            item {
                Compact {
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { picker.launch("*/*") }) { Text("Import Sharesies CSV", maxLines = 1) }
                        OutlinedButton(onClick = { adding = true }) { Text("Add transaction", maxLines = 1) }
                        OutlinedButton(onClick = { vm.confirmHoldings() }) { Text("Confirm up to date", maxLines = 1) }
                    }
                    Text("Sharesies → Manage → Download reports → transaction report (CSV). The file is checked first (dry run) " +
                            "and imported only after you confirm. No Sharesies password is ever used.",
                        style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    msg?.let { m -> Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(m, style = MaterialTheme.typography.labelMedium, modifier = Modifier.weight(1f))
                        TextButton(onClick = { vm.clearPortfolioMessage() }) { Text("OK") }
                    } }
                }
            }
            item {
                if (StateBox(p != null, st.loading, st.error, st.offline, "No holdings yet.") { vm.refreshNow() } && p != null) {
                    val t = p.totals
                    Compact(title = "Summary (USD, average-cost method)") {
                        MetricLine("Market value", "US$" + Fmt.num(t?.marketValue))
                        MetricLine("Unrealised P/L", "US$" + Fmt.num(t?.unrealised), changeColor(t?.unrealised))
                        MetricLine("Realised P/L", "US$" + Fmt.num(t?.realised), changeColor(t?.realised))
                        MetricLine("Brokerage fees", "US$" + Fmt.num(t?.fees))
                        MetricLine("FX fees", "NZ$" + Fmt.num(t?.fxFeesNzd))
                        Text("Holdings confirmed: ${Fmt.bothZones(p.confirmedAt, NZ)}" +
                                (p.ageDays?.let { " ($it day(s) ago)" } ?: ""), style = MaterialTheme.typography.labelSmall,
                            color = if (p.stale) mc.warn else MaterialTheme.colorScheme.onSurfaceVariant)
                        if (p.stale && p.positions.isNotEmpty()) Text("Not confirmed recently: SELL/HOLD ideas are paused until you import or confirm.",
                            style = MaterialTheme.typography.labelSmall, color = mc.warn)
                        p.problems.forEach { Text("⚠ $it", style = MaterialTheme.typography.labelSmall, color = mc.warn) }
                        Text(p.note, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (p.positions.none { it.held }) Text("No current holdings recorded. The watchlist is not treated as holdings.",
                        color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(16.dp))
                }
            }
            items(p?.positions.orEmpty().filter { it.held }, key = { it.symbol }) { PositionItem(it, vm) }
            p?.positions?.filter { !it.held }?.takeIf { it.isNotEmpty() }?.let { closed ->
                item { SectionTitle("  Closed positions") }
                items(closed, key = { "c|" + it.symbol }) { PositionItem(it, vm) }
            }
            item {
                TextButton(onClick = { showTx = !showTx; if (showTx) vm.refreshTransactions() }, modifier = Modifier.padding(horizontal = 8.dp)) {
                    Text(if (showTx) "Hide transactions" else "Show transactions (${tx.data?.size ?: "…"})")
                }
            }
            if (showTx) items(tx.data.orEmpty(), key = { "t|" + it.id }) { t ->
                Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("${t.tradeDate} ${t.side} ${Fmt.num(t.quantity, 4)} ${t.symbol} @ ${Fmt.num(t.price)} · fee ${Fmt.num(t.fee)} · ${t.source}",
                        style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f),
                        color = if (t.side == "BUY") mc.buy else mc.sell)
                    IconButton(onClick = { confirmDelete = t.id }) { Icon(Icons.Filled.Delete, "Delete transaction ${t.id}") }
                }
            }
            imps.data?.takeIf { it.isNotEmpty() }?.let { list ->
                item { SectionTitle("  Import history") }
                items(list, key = { "i|" + it.id }) { b ->
                    Row(Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text("#${b.id} ${Fmt.bothZones(b.createdAt, NZ).substringBefore(" ·")} · ${b.rowsAdded} new, ${b.duplicates} duplicate, " +
                                "${b.skipped} skipped" + (b.rolledBackAt?.let { " · rolled back" } ?: ""),
                            style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                        if (b.rolledBackAt == null && b.rowsAdded > 0)
                            TextButton(onClick = { confirmRollback = b.id }) { Text("Undo", maxLines = 1) }
                    }
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
    confirmRollback?.let { id ->
        AlertDialog(onDismissRequest = { confirmRollback = null },
            confirmButton = { TextButton(onClick = { vm.rollbackImport(id); confirmRollback = null }) { Text("Undo import") } },
            dismissButton = { TextButton(onClick = { confirmRollback = null }) { Text("Cancel") } },
            title = { Text("Undo import #$id?") },
            text = { Text("Removes exactly the transactions this import added. Positions, P/L and Trade Ideas are recalculated.") })
    }
    if (adding) AddTransactionDialog(onDismiss = { adding = false }) { vm.addTransaction(it); adding = false }
    preview?.let { r ->
        AlertDialog(onDismissRequest = { vm.cancelImport() },
            confirmButton = { TextButton(enabled = r.missingRequired.isEmpty() && r.parsed > 0, onClick = { vm.confirmImport() }) {
                Text("Import ${r.parsed}") } },
            dismissButton = { TextButton(onClick = { vm.cancelImport() }) { Text("Cancel") } },
            title = { Text("CSV check (nothing imported yet)") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    r.hint?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    if (r.missingRequired.isNotEmpty() && r.hint == null) Text("Missing required columns: ${r.missingRequired.joinToString()}. " +
                            "Please send a sample (values blanked) so the mapping can be added.", color = MaterialTheme.colorScheme.error)
                    Text("Rows ready: ${r.parsed} (${r.newInFile} new) · rows skipped: ${r.errors.size}")
                    Text("Columns used: " + r.mapping.entries.joinToString { "${it.key}←${it.value}" }, style = MaterialTheme.typography.labelSmall)
                    if (r.unmappedColumns.isNotEmpty()) Text("Ignored columns: ${r.unmappedColumns.joinToString()}", style = MaterialTheme.typography.labelSmall)
                    r.errors.take(10).forEach { e -> Text("Line ${e.line}: ${e.problems.joinToString()}", style = MaterialTheme.typography.labelSmall) }
                    Text("Duplicates are skipped automatically.", style = MaterialTheme.typography.labelSmall)
                }
            })
    }
    confirmDelete?.let { id ->
        AlertDialog(onDismissRequest = { confirmDelete = null },
            confirmButton = { TextButton(onClick = { vm.deleteTransaction(id); confirmDelete = null }) { Text("Delete") } },
            dismissButton = { TextButton(onClick = { confirmDelete = null }) { Text("Cancel") } },
            title = { Text("Delete this transaction?") }, text = { Text("Positions and P/L are recalculated.") })
    }
}

@Composable
private fun PositionItem(x: Position, vm: AppViewModel) {
    Card(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 3.dp).clickable { vm.openDetail(x.symbol) },
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.padding(horizontal = 10.dp, vertical = 8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(x.symbol, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                Column(horizontalAlignment = Alignment.End) {
                    FlashText("D|${x.symbol}|price", Fmt.num(x.lastPrice), fontWeight = FontWeight.SemiBold)
                    Text(if (x.held) "P/L ${arrowPct(x.unrealisedPct)}" else "Realised US$${Fmt.num(x.realised)}",
                        color = changeColor(if (x.held) x.unrealisedPct else x.realised), style = MaterialTheme.typography.labelSmall)
                }
            }
            Text(listOf("${Fmt.num(x.shares, 4)} sh", "avg US$${Fmt.num(x.avgCost)}", "value US$${Fmt.num(x.marketValue)}",
                "unrealised US$${Fmt.num(x.unrealised)}", "fees US$${Fmt.num(x.fees)}").joinToString(" · "),
                style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (!x.scannerCoverage) Text("${x.market ?: "Other market"}: held, but not scanned (NASDAQ only) — no SELL/HOLD ideas",
                style = MaterialTheme.typography.labelSmall, color = LocalMarketColors.current.warn)
            if (x.held && x.lastPrice == null) Text("No price yet: value and P/L unavailable", style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
private fun AddTransactionDialog(onDismiss: () -> Unit, onSave: (NewTransaction) -> Unit) {
    var date by remember { mutableStateOf(LocalDate.now().toString()) }
    var sym by remember { mutableStateOf("") }
    var side by remember { mutableStateOf("BUY") }
    var qty by remember { mutableStateOf("") }
    var price by remember { mutableStateOf("") }
    var fee by remember { mutableStateOf("") }
    var fx by remember { mutableStateOf("") }
    val q = qty.toDoubleOrNull(); val px = price.toDoubleOrNull()
    val valid = Symbols.isValid(sym) && q != null && q > 0 && px != null && px > 0 &&
            runCatching { LocalDate.parse(date) }.isSuccess
    val num = KeyboardOptions(keyboardType = KeyboardType.Decimal)
    AlertDialog(onDismissRequest = onDismiss,
        confirmButton = { TextButton(enabled = valid, onClick = {
            onSave(NewTransaction(date, sym, side, q!!, px!!, fee.toDoubleOrNull() ?: 0.0, fx.toDoubleOrNull()))
        }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
        title = { Text("Add transaction") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Row { listOf("BUY", "SELL").forEach { s -> FilterChip(side == s, { side = s }, { Text(s) }); Spacer(Modifier.padding(3.dp)) } }
                OutlinedTextField(sym, { sym = it.uppercase().filter(Char::isLetter).take(5) }, label = { Text("Symbol") }, singleLine = true,
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters))
                OutlinedTextField(date, { date = it.take(10) }, label = { Text("Trade date (YYYY-MM-DD)") }, singleLine = true)
                OutlinedTextField(qty, { qty = it.filter { c -> c.isDigit() || c == '.' } }, label = { Text("Shares (fractional OK)") },
                    singleLine = true, keyboardOptions = num)
                OutlinedTextField(price, { price = it.filter { c -> c.isDigit() || c == '.' } }, label = { Text("Price per share (USD)") },
                    singleLine = true, keyboardOptions = num)
                OutlinedTextField(fee, { fee = it.filter { c -> c.isDigit() || c == '.' } }, label = { Text("Brokerage fee (USD, optional)") },
                    singleLine = true, keyboardOptions = num)
                OutlinedTextField(fx, { fx = it.filter { c -> c.isDigit() || c == '.' } }, label = { Text("NZD per USD rate (optional)") },
                    singleLine = true, keyboardOptions = num)
            }
        })
}
