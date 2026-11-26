package nz.nst.nasdaqscanner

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
import androidx.compose.ui.Modifier
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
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
        setContent {
            val theme by vm.theme.collectAsState()
            val loggedIn by vm.loggedIn.collectAsState()
            val owner = LocalLifecycleOwner.current
            // Foreground-only refresh loop: paused when the app is in the background, resumed when visible.
            LaunchedEffect(loggedIn) {
                if (!loggedIn) return@LaunchedEffect
                owner.repeatOnLifecycle(Lifecycle.State.STARTED) { vm.runRefreshLoop() }
            }
            ScannerTheme(theme) {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) { AppRoot(vm) }
            }
        }
    }
}
