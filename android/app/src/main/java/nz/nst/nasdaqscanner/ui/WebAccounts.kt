@file:OptIn(ExperimentalLayoutApi::class)

package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import nz.nst.nasdaqscanner.core.I18n
import nz.nst.nasdaqscanner.core.WebAccount

/** Password field with a Show / Hide button (owner 2026-12-08). */
@Composable
private fun PasswordField(value: String, label: String, onChange: (String) -> Unit) {
    var show by remember { mutableStateOf(false) }
    OutlinedTextField(
        value = value, onValueChange = onChange, singleLine = true, label = { Text(label) },
        visualTransformation = if (show) VisualTransformation.None else PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false,
            capitalization = KeyboardCapitalization.None),
        trailingIcon = { TextButton(onClick = { show = !show }) { Text(if (show) "Hide" else "Show") } },
        modifier = Modifier.fillMaxWidth(),
    )
}

/** Settings → Web dashboard accounts: list, create, change any account's password, delete. */
@Composable
fun WebAccountsGroup(vm: AppViewModel) {
    val accounts by vm.webAccounts.collectAsState()
    val msg by vm.webAccountMessage.collectAsState()
    LaunchedEffect(Unit) { vm.webAccountMessage.value = null; vm.refreshWebAccounts() }
    var user by remember { mutableStateOf("") }
    var pass by remember { mutableStateOf("") }
    var admin by remember { mutableStateOf(true) }
    var pwFor by remember { mutableStateOf<WebAccount?>(null) }
    var delFor by remember { mutableStateOf<WebAccount?>(null) }

    SectionCard("Web dashboard accounts") {
        Text("Accounts for signing in to the web dashboard. This app's access token has full rights, so you can manage them here.",
            style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        val list = accounts.data
        when {
            list == null && accounts.error != null -> Text(accounts.error!!, color = MaterialTheme.colorScheme.error)
            list == null -> OutlinedButton(onClick = { vm.refreshWebAccounts() }) { Text("Load accounts") }
            list.isEmpty() -> Text("No accounts yet.")
            else -> list.forEach { a ->
                HorizontalDivider(Modifier.padding(vertical = 4.dp))
                // Name and details use the full width; the buttons go on their own line (never squeezes the name).
                M3Plain(a.username, bold = true)
                Text(if (a.role == "admin") "Admin (full rights)" else "Member", style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                M3Plain(I18n.t("Last sign-in") + ": " + (a.lastLoginAt?.replace('T', ' ')?.take(16)?.plus(" UTC") ?: I18n.t("never")), small = true)
                FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    TextButton(onClick = { pwFor = a }) { Text("Change password") }
                    TextButton(onClick = { delFor = a }) { Text("Delete", color = MaterialTheme.colorScheme.error) }
                }
            }
        }
        HorizontalDivider(Modifier.padding(vertical = 8.dp))
        Text("Create account", fontWeight = FontWeight.SemiBold)
        OutlinedTextField(user, { user = it }, singleLine = true, label = { Text("Username") },
            keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, capitalization = KeyboardCapitalization.None),
            modifier = Modifier.fillMaxWidth())
        PasswordField(pass, "Password") { pass = it }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            FilterChip(admin, { admin = true }, { Text("Admin (full rights)") })
            FilterChip(!admin, { admin = false }, { Text("Member") })
        }
        Button(onClick = { vm.createWebAccount(user, pass, if (admin) "admin" else "member"); pass = "" },
            enabled = user.isNotBlank() && pass.isNotEmpty(), modifier = Modifier.fillMaxWidth()) { Text("Create account") }
        if (msg != null) Text(msg!!, color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(top = 4.dp))
    }

    pwFor?.let { a ->
        var np by remember(a.id) { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { pwFor = null },
            title = { M3Plain(I18n.t("Change password") + ": " + a.username) },
            text = { PasswordField(np, "New password") { np = it } },
            confirmButton = { TextButton(enabled = np.isNotEmpty(), onClick = { vm.setWebAccountPassword(a.id, np); pwFor = null }) { Text("Save") } },
            dismissButton = { TextButton(onClick = { pwFor = null }) { Text("Cancel") } },
        )
    }
    delFor?.let { a ->
        AlertDialog(
            onDismissRequest = { delFor = null },
            title = { M3Plain(a.username) },
            text = { Text("Delete this account? It is signed out immediately.") },
            confirmButton = { TextButton(onClick = { vm.deleteWebAccount(a.id); delFor = null }) { Text("Delete", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { delFor = null }) { Text("Cancel") } },
        )
    }
}

/** User-entered text (account names) shown as-is, never passed through translation. */
@Composable
private fun M3Plain(text: String, bold: Boolean = false, small: Boolean = false) =
    androidx.compose.material3.Text(text, fontWeight = if (bold) FontWeight.SemiBold else null,
        style = if (small) MaterialTheme.typography.labelSmall else MaterialTheme.typography.bodyMedium)
