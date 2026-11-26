package nz.nst.nasdaqscanner.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

/**
 * NASDAQ Scanner design system (docs/ANDROID_DESIGN_SPEC.md):
 * - market colours: BLUE = up, RED = down, neutral grey = unchanged (always paired with ▲ ▼ or a sign);
 * - dark theme by default; navy brand palette shared with the web dashboard;
 * - tabular (fixed-width) digits everywhere so numbers line up in columns.
 */
data class MarketColors(val up: Color, val down: Color, val neutral: Color, val warn: Color, val brand: Color)

val LocalMarketColors = staticCompositionLocalOf {
    MarketColors(Color(0xFF3B82F6), Color(0xFFEF4444), Color(0xFF8B96A8), Color(0xFFF59E0B), Color(0xFF3B82F6))
}

object Brand {
    val Navy = Color(0xFF0B1A33)
    val Blue = Color(0xFF3B82F6)
    val BlueDeep = Color(0xFF1D4ED8)
    val Red = Color(0xFFEF4444)
    val RedDeep = Color(0xFFB91C1C)
}

private val DarkScheme = darkColorScheme(
    primary = Brand.Blue, onPrimary = Color.White, primaryContainer = Color(0xFF13305E), onPrimaryContainer = Color(0xFFD6E4FF),
    secondary = Color(0xFF93A4C3), onSecondary = Color(0xFF0B1220),
    background = Color(0xFF0B1220), onBackground = Color(0xFFE6EAF2),
    surface = Color(0xFF111A2B), onSurface = Color(0xFFE6EAF2),
    surfaceVariant = Color(0xFF18233A), onSurfaceVariant = Color(0xFF9AA6BD),
    outline = Color(0xFF2A3650), error = Color(0xFFFF6B6B),
)
private val LightScheme = lightColorScheme(
    primary = Brand.BlueDeep, onPrimary = Color.White, primaryContainer = Color(0xFFDCE8FF), onPrimaryContainer = Color(0xFF0B1A33),
    secondary = Color(0xFF3D4F70), background = Color(0xFFF5F7FB), onBackground = Color(0xFF111827),
    surface = Color.White, onSurface = Color(0xFF111827), surfaceVariant = Color(0xFFEDF1F7),
    onSurfaceVariant = Color(0xFF55607A), outline = Color(0xFFD5DBE7), error = Color(0xFFB91C1C),
)

private val Tnum = "tnum"
private fun t(size: Int, weight: FontWeight = FontWeight.Normal, line: Int = size + 6) =
    TextStyle(fontSize = size.sp, fontWeight = weight, lineHeight = line.sp, fontFeatureSettings = Tnum)

private val AppTypography = Typography(
    headlineMedium = t(26, FontWeight.Bold, 32), headlineSmall = t(22, FontWeight.Bold, 28),
    titleLarge = t(20, FontWeight.SemiBold), titleMedium = t(16, FontWeight.SemiBold), titleSmall = t(14, FontWeight.SemiBold),
    bodyLarge = t(15), bodyMedium = t(14), bodySmall = t(12, line = 16),
    labelLarge = t(14, FontWeight.Medium), labelMedium = t(12, FontWeight.Medium, 16), labelSmall = t(11, line = 14),
)

@Composable
fun ScannerTheme(mode: String, content: @Composable () -> Unit) {
    val dark = when (mode) { "dark" -> true; "light" -> false; else -> isSystemInDarkTheme() }
    val mc = if (dark) MarketColors(Color(0xFF60A5FA), Color(0xFFF87171), Color(0xFF8B96A8), Color(0xFFFBBF24), Brand.Blue)
    else MarketColors(Brand.BlueDeep, Brand.RedDeep, Color(0xFF55607A), Color(0xFFB45309), Brand.BlueDeep)
    CompositionLocalProvider(LocalMarketColors provides mc) {
        MaterialTheme(colorScheme = if (dark) DarkScheme else LightScheme, typography = AppTypography, content = content)
    }
}
