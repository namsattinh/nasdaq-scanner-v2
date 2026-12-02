package nz.nst.nasdaqscanner

import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.ui.Modifier
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import nz.nst.nasdaqscanner.monitor.AlertMonitor
import nz.nst.nasdaqscanner.ui.AppRoot
import nz.nst.nasdaqscanner.ui.AppViewModel
import nz.nst.nasdaqscanner.ui.ScannerTheme

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        // Respect the phone's "remove animations" accessibility setting as "reduce motion".
        val animScale = Settings.Global.getFloat(contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f)
        if (animScale == 0f && !vm.reduceMotion.value) vm.setReduceMotion(true)
        // Keep the optional background alert check in line with the saved settings (idempotent).
        AlertMonitor.sync(this, vm.alertSettings.value, vm.loggedIn.value)
        if (savedInstanceState == null) openFromNotification(intent)
        setContent {
            val theme by vm.theme.collectAsState()
            val lang by vm.language.collectAsState()
            val loggedIn by vm.loggedIn.collectAsState()
            val owner = LocalLifecycleOwner.current
            // Foreground-only refresh loop: paused when the app is in the background, resumed when visible.
            LaunchedEffect(loggedIn) {
                if (!loggedIn) return@LaunchedEffect
                owner.repeatOnLifecycle(Lifecycle.State.STARTED) { vm.runRefreshLoop() }
            }
            // Status/navigation bar icons follow the APP theme (not the phone's), so they stay readable in dark mode.
            val dark = when (theme) { "dark" -> true; "light" -> false; else -> androidx.compose.foundation.isSystemInDarkTheme() }
            LaunchedEffect(dark) {
                val transparent = android.graphics.Color.TRANSPARENT
                enableEdgeToEdge(
                    statusBarStyle = if (dark) androidx.activity.SystemBarStyle.dark(transparent)
                        else androidx.activity.SystemBarStyle.light(transparent, transparent),
                    navigationBarStyle = if (dark) androidx.activity.SystemBarStyle.dark(transparent)
                        else androidx.activity.SystemBarStyle.light(transparent, transparent))
            }
            // Changing the language re-composes every screen so all texts switch at once.
            key(lang) {
                ScannerTheme(theme) {
                    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { AppRoot(vm) }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openFromNotification(intent)
    }

    /** A tapped alert notification opens that stock (symbol validated like any other input). */
    private fun openFromNotification(i: Intent?) {
        val sym = i?.getStringExtra(AlertMonitor.EXTRA_SYMBOL) ?: return
        i.removeExtra(AlertMonitor.EXTRA_SYMBOL)
        if (vm.loggedIn.value && Regex("^[A-Z]{1,5}$").matches(sym)) vm.openDetail(sym)
    }
}
