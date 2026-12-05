package me.jegxiao.lanlink.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val LightColors = lightColorScheme(
    primary = Color(0xFF1B6EF3),
    onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFD9E6FF),
    onPrimaryContainer = Color(0xFF001A41),
    secondary = Color(0xFF00856F),
    onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFC8F5E9),
    onSecondaryContainer = Color(0xFF002019),
    tertiary = Color(0xFF8A5A00),
    onTertiary = Color(0xFFFFFFFF),
    background = Color(0xFFF6F8FC),
    onBackground = Color(0xFF171A21),
    surface = Color(0xFFFFFFFF),
    onSurface = Color(0xFF171A21),
    surfaceVariant = Color(0xFFE9EDF4),
    onSurfaceVariant = Color(0xFF5A6475),
    outline = Color(0xFFC3CAD6),
    error = Color(0xFFBA1A1A),
    onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6),
    onErrorContainer = Color(0xFF410002),
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF4C8DFF),
    onPrimary = Color(0xFF07101F),
    primaryContainer = Color(0xFF0A3D8F),
    onPrimaryContainer = Color(0xFFD9E6FF),
    secondary = Color(0xFF2BD4A4),
    onSecondary = Color(0xFF04130E),
    secondaryContainer = Color(0xFF00513F),
    onSecondaryContainer = Color(0xFFC8F5E9),
    tertiary = Color(0xFFFFC857),
    onTertiary = Color(0xFF2A1A00),
    background = Color(0xFF0F1115),
    onBackground = Color(0xFFE8EBF2),
    surface = Color(0xFF171A21),
    onSurface = Color(0xFFE8EBF2),
    surfaceVariant = Color(0xFF1D212A),
    onSurfaceVariant = Color(0xFF8B93A5),
    outline = Color(0xFF2A2F3A),
    error = Color(0xFFFF6B6B),
    onError = Color(0xFF2A0000),
    errorContainer = Color(0xFF93000A),
    onErrorContainer = Color(0xFFFFDAD6),
)

@Composable
fun LanLinkTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        content = content,
    )
}