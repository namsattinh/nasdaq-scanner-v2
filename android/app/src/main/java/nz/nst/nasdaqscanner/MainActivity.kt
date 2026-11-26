package nz.nst.nasdaqscanner

import android.os.Bundle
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
import androidx.compose.ui.Modifier
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import nz.nst.nasdaqscanner.ui.AppRoot
import nz.nst.nasdaqscanner.ui.AppViewModel
import nz.nst.nasdaqscanner.ui.ScannerTheme

class MainActivity : ComponentActivity() {
    private val vm: AppViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            val theme by vm.theme.collectAsState()
            val loggedIn by vm.loggedIn.collectAsState()
            val minutes by vm.refreshMinutes.collectAsState()
            val owner = LocalLifecycleOwner.current
            // Foreground-only refresh: stops when the app is in the background (no battery or server load).
            LaunchedEffect(loggedIn, minutes) {
                if (!loggedIn) return@LaunchedEffect
                owner.repeatOnLifecycle(Lifecycle.State.STARTED) {
                    vm.refreshAll()
                    if (minutes <= 0) return@repeatOnLifecycle
                    while (true) {
                        delay(minutes * 60_000L)
                        vm.autoRefresh()
                    }
                }
            }
            ScannerTheme(theme) {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { AppRoot(vm) }
            }
        }
    }
}
