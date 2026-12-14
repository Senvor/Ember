package dev.senvor.ember.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import dev.senvor.ember.R

// Same palette as the desktop app (ui.py)
val Bg = Color(0xFF121212)
val Panel = Color(0xFF1B1B1B)
val Card = Color(0xFF242424)
val Fg = Color(0xFFEAEAEA)
val Dim = Color(0xFF9A9A9A)
val Accent = Color(0xFFFF6A1A)
val Gold = Color(0xFFFFB020)

// Full-screen player: secondary text and idle icons sit on a dark, cover-tinted
// backdrop, so they get a lighter grey than Dim (WCAG AA, 4.5:1 or better there).
val OnGlass = Color(0xFFD6D6D6)
val OnGlassTrack = Color(0x52FFFFFF)

val Grotesk = FontFamily(
    Font(R.font.space_grotesk_medium, FontWeight.Normal),
    Font(R.font.space_grotesk_medium, FontWeight.Medium),
    Font(R.font.space_grotesk_bold, FontWeight.SemiBold),
    Font(R.font.space_grotesk_bold, FontWeight.Bold),
)
val Mono = FontFamily(Font(R.font.jet_brains_mono_medium, FontWeight.Medium))

private val type = Typography().let { t ->
    fun TextStyle.g() = copy(fontFamily = Grotesk)
    Typography(
        displaySmall = t.displaySmall.g().copy(fontWeight = FontWeight.Bold),
        headlineMedium = t.headlineMedium.g().copy(fontWeight = FontWeight.Bold, letterSpacing = (-0.5).sp),
        headlineSmall = t.headlineSmall.g().copy(fontWeight = FontWeight.Bold),
        titleLarge = t.titleLarge.g().copy(fontWeight = FontWeight.Bold),
        titleMedium = t.titleMedium.g().copy(fontWeight = FontWeight.SemiBold),
        titleSmall = t.titleSmall.g(),
        bodyLarge = t.bodyLarge.g(),
        bodyMedium = t.bodyMedium.g(),
        bodySmall = t.bodySmall.g(),
        labelLarge = t.labelLarge.g().copy(fontWeight = FontWeight.SemiBold),
        labelMedium = t.labelMedium.g(),
        labelSmall = t.labelSmall.g(),
    )
}

@Composable
fun EmberTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Accent,
            onPrimary = Color.Black,
            secondary = Gold,
            background = Bg,
            onBackground = Fg,
            surface = Bg,
            onSurface = Fg,
            surfaceVariant = Card,
            onSurfaceVariant = Dim,
            surfaceContainer = Panel,
            surfaceContainerHigh = Card,
            surfaceContainerHighest = Color(0xFF2C2C2C),
            surfaceContainerLow = Panel,
            outline = Color(0xFF3A3A3A),
            outlineVariant = Color(0xFF2A2A2A),
        ),
        typography = type,
        content = content,
    )
}
