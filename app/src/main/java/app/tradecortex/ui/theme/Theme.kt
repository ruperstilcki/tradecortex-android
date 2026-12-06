package app.tradecortex.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val Brand = Color(0xFF0F7B6C)
val Gold = Color(0xFFE0A526)

private val ProfitLight = Color(0xFF15803D)
private val LossLight = Color(0xFFC62828)
private val ProfitDark = Color(0xFF4ADE80)
private val LossDark = Color(0xFFFF7A7A)

private val LightColors = lightColorScheme(
    primary = Brand,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFC9F0E6),
    onPrimaryContainer = Color(0xFF00201A),
    secondary = Color(0xFF4A6360),
    secondaryContainer = Color(0xFFCCE8E3),
    onSecondaryContainer = Color(0xFF051F1C),
    tertiary = Color(0xFF8A5A00),
    tertiaryContainer = Color(0xFFFFDDB0),
    background = Color(0xFFF6FAF8),
    surface = Color(0xFFF6FAF8),
    surfaceVariant = Color(0xFFDAE5E1),
    onSurfaceVariant = Color(0xFF3F4946),
    surfaceContainerLowest = Color(0xFFFFFFFF),
    surfaceContainerLow = Color(0xFFEEF4F1),
    surfaceContainer = Color(0xFFE8EFEC),
    surfaceContainerHigh = Color(0xFFE2E9E6),
    surfaceContainerHighest = Color(0xFFDCE4E0),
    outline = Color(0xFF6F7976),
    outlineVariant = Color(0xFFBEC9C5),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF7DD8C4),
    onPrimary = Color(0xFF00382F),
    primaryContainer = Color(0xFF005045),
    onPrimaryContainer = Color(0xFFC9F0E6),
    secondary = Color(0xFFB1CCC7),
    secondaryContainer = Color(0xFF334B48),
    onSecondaryContainer = Color(0xFFCCE8E3),
    tertiary = Color(0xFFFFB95A),
    tertiaryContainer = Color(0xFF684300),
    background = Color(0xFF0E1513),
    surface = Color(0xFF0E1513),
    surfaceVariant = Color(0xFF3F4946),
    onSurfaceVariant = Color(0xFFBEC9C5),
    surfaceContainerLowest = Color(0xFF090F0D),
    surfaceContainerLow = Color(0xFF161D1B),
    surfaceContainer = Color(0xFF1A211F),
    surfaceContainerHigh = Color(0xFF252B29),
    surfaceContainerHighest = Color(0xFF2F3634),
    outline = Color(0xFF899390),
    outlineVariant = Color(0xFF3F4946),
)

@Composable
fun TradeCortexTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (isSystemInDarkTheme()) DarkColors else LightColors, content = content)
}

/** Green for gains, red for losses, readable in both themes. */
object PnlColors {
    val profit: Color @Composable get() = if (isSystemInDarkTheme()) ProfitDark else ProfitLight
    val loss: Color @Composable get() = if (isSystemInDarkTheme()) LossDark else LossLight

    @Composable
   
    fun of(value: Double?): Color = when {
        value == null || value == 0.0 -> MaterialTheme.colorScheme.onSurfaceVariant
        value > 0 -> profit
        else -> loss
    }
}
