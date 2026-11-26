package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color

data class MarketColors(val up: Color, val down: Color, val neutral: Color, val warn: Color)

val LocalMarketColors = staticCompositionLocalOf { MarketColors(Color(0xFF11803A), Color(0xFFB42318), Color.Gray, Color(0xFFB54708)) }

private val Light = lightColorScheme(
    primary = Color(0xFF0B5CAD), onPrimary = Color.White,
    secondary = Color(0xFF3D5A80), background = Color(0xFFFAFBFC), surface = Color.White,
    surfaceVariant = Color(0xFFEEF2F6), onSurfaceVariant = Color(0xFF5B6570),
)
private val Dark = darkColorScheme(
    primary = Color(0xFF6AA9FF), onPrimary = Color(0xFF002A54),
    secondary = Color(0xFF9DB7DA), background = Color(0xFF111418), surface = Color(0xFF171B20),
    surfaceVariant = Color(0xFF1D232A), onSurfaceVariant = Color(0xFF9AA4AE),
)

@Composable
fun ScannerTheme(mode: String, content: @Composable () -> Unit) {
    val dark = when (mode) { "dark" -> true; "light" -> false; else -> isSystemInDarkTheme() }
    val mc = if (dark) MarketColors(Color(0xFF4CC27A), Color(0xFFFF6B5E), Color(0xFF9AA4AE), Color(0xFFF5B754))
    else MarketColors(Color(0xFF11803A), Color(0xFFB42318), Color(0xFF5B6570), Color(0xFFB54708))
    androidx.compose.runtime.CompositionLocalProvider(LocalMarketColors provides mc) {
        MaterialTheme(colorScheme = if (dark) Dark else Light, content = content)
    }
}
