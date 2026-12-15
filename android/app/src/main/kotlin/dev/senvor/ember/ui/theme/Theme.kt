package dev.senvor.ember.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.LocalContentColor
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import dev.senvor.ember.R

// Same palette as the desktop app (ui.py)
// v1.3.10: surfaces are spaced further apart so cards, chips and sheets read as
// separate layers, and Dim is lighter so secondary text clears 4.5:1 even on Card.
// v1.3.10 redesign (Spotify / YT Music inspired): a layered near-black base.
val Bg = Color(0xFF121212)        // page background
val Panel = Color(0xFF181818)     // surface: sheets, bottom bar, miniplayer base
val CardLow = Color(0xFF1F1F1F)   // lowest elevated card
val Card = Color(0xFF282828)      // cards, chips, fields
val CardHigh = Color(0xFF333333)  // pressed / hover / selected surface
val Fg = Color(0xFFFFFFFF)        // primary text and icons
val Dim = Color(0xFFB3B3B3)       // secondary text and icons (>= 4.5:1 on every surface)
val Faint = Color(0xFF7A7A7A)     // tertiary / disabled (>= 3:1 on Bg and Panel)
/** Hairlines and chip borders: 3:1 or better against Bg and Panel (non-text contrast). */
val Line = Faint
val LineSoft = Color(0xFF3A3A3A)
// Ember orange: the one accent, for primary actions, progress and the play button.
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

/** The one color scheme. Every role Material reads is set, so no component falls back
 *  to the library's purple/near-black defaults. Ember does not use dynamic (Material You)
 *  color on purpose: the palette is fixed and dark everywhere. */
val EmberColors = darkColorScheme(
    primary = Accent,
    onPrimary = Color.Black,
    primaryContainer = Color(0xFF5A2508),
    onPrimaryContainer = Color(0xFFFFDBC9),
    inversePrimary = Color(0xFFA04000),
    secondary = Gold,
    onSecondary = Color.Black,
    secondaryContainer = CardHigh,
    onSecondaryContainer = Fg,
    tertiary = Gold,
    onTertiary = Color.Black,
    tertiaryContainer = CardHigh,
    onTertiaryContainer = Fg,
    background = Bg,
    onBackground = Fg,
    surface = Bg,
    onSurface = Fg,
    surfaceVariant = Card,
    onSurfaceVariant = Dim,
    surfaceTint = Color.Transparent,
    inverseSurface = Fg,
    inverseOnSurface = Bg,
    error = Color(0xFFFF8A80),
    onError = Color.Black,
    errorContainer = Color(0xFF5C1A16),
    onErrorContainer = Color(0xFFFFDAD6),
    outline = Line,
    outlineVariant = LineSoft,
    scrim = Color.Black,
    surfaceBright = CardHigh,
    surfaceDim = Bg,
    surfaceContainerLowest = Color(0xFF0E0E0E),
    surfaceContainerLow = Panel,
    surfaceContainer = CardLow,
    surfaceContainerHigh = Card,
    surfaceContainerHighest = CardHigh,
)

/** WCAG relative-luminance contrast ratio between two opaque colors. */
fun contrast(a: Color, b: Color): Double {
    fun lum(c: Color): Double {
        fun ch(v: Float): Double = if (v <= 0.03928f) v / 12.92 else Math.pow((v + 0.055) / 1.055, 2.4)
        return 0.2126 * ch(c.red) + 0.7152 * ch(c.green) + 0.0722 * ch(c.blue)
    }
    val (hi, lo) = lum(a).let { la -> lum(b).let { lb -> if (la > lb) la to lb else lb to la } }
    return (hi + 0.05) / (lo + 0.05)
}

@Composable
fun EmberTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = EmberColors, typography = type) {
        // Root cause of "black text on black": nothing wrapped the app in a Surface, so every
        // Text/Icon without an explicit color drew in LocalContentColor's default, Color.Black.
        CompositionLocalProvider(LocalContentColor provides Fg, content = content)
    }
}
