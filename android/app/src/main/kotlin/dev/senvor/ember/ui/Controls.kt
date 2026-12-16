package dev.senvor.ember.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.DownloadDone
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.OutlinedIconButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.CardHigh
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Faint
import dev.senvor.ember.ui.theme.Fg

/*
 * Icon-only controls (v1.3.12). An action shows its icon or its word, never both:
 * the word lives in contentDescription for TalkBack and the tests. Every motion
 * here is 150-300 ms and is skipped when the system's animations are off.
 */

/** One set of sizes for every row of icon actions, so they line up. */
object ActionSize {
    val Touch = 48.dp      // every small action: Material's minimum touch target
    val Icon = 24.dp       // the glyph inside it
    val Play = 56.dp       // the orange Play, centred on the same line
    val PlayIcon = 30.dp
    val Gap = 12.dp
}

/**
 * A row of icon actions: everything centred on one line, the same gap between
 * each. Used for the Play / Shuffle / Save / Download rows on every page.
 */
@Composable
fun ActionRow(modifier: Modifier = Modifier, content: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit) {
    androidx.compose.foundation.layout.Row(
        modifier,
        horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(ActionSize.Gap),
        verticalAlignment = Alignment.CenterVertically,
        content = content,
    )
}

/** Heart that fills from the centre and pops when liked, and settles back when unliked. */
@Composable
fun AnimatedHeart(liked: Boolean, modifier: Modifier = Modifier, idle: Color = Dim, size: Dp = 24.dp) {
    val reduce = reducedMotion()
    val fill by animateFloatAsState(
        if (liked) 1f else 0f,
        if (reduce) snap() else tween(220, easing = FastOutSlowInEasing),
        label = "heartFill",
    )
    Box(
        modifier.size(size).popOnChange(liked, if (liked) 1.35f else 0.85f)
            .semantics { contentDescription = if (liked) "Unlike" else "Like" },
        contentAlignment = Alignment.Center,
    ) {
        Icon(Icons.Rounded.FavoriteBorder, null, tint = lerp(idle, Accent, fill), modifier = Modifier.size(size))
        Icon(
            Icons.Rounded.Favorite, null, tint = Accent,
            modifier = Modifier.size(size).graphicsLayer {
                alpha = fill
                scaleX = 0.3f + 0.7f * fill
                scaleY = 0.3f + 0.7f * fill
            },
        )
    }
}

/**
 * Play triangle that morphs into the two pause bars (and back). Drawn as two
 * quads whose corners slide between the shapes, so it's one glyph changing,
 * not two icons swapping.
 */
@Composable
fun PlayPauseGlyph(playing: Boolean, modifier: Modifier = Modifier, tint: Color = Fg, size: Dp = 30.dp) {
    val reduce = reducedMotion()
    val t by animateFloatAsState(
        if (playing) 1f else 0f,
        if (reduce) snap() else tween(240, easing = FastOutSlowInEasing),
        label = "playMorph",
    )
    Canvas(modifier.size(size).semantics { contentDescription = if (playing) "Pause" else "Play" }) {
        val k = this.size.minDimension / 24f
        fun pt(px: Float, py: Float, ax: Float, ay: Float) = Offset((px + (ax - px) * t) * k, (py + (ay - py) * t) * k)
        // play (24-unit box): triangle (8,5) (19,12) (8,19), split at x = 13.5
        // pause: bars (6,5)-(10,19) and (14,5)-(18,19)
        val left = listOf(pt(8f, 5f, 6f, 5f), pt(13.5f, 8.5f, 10f, 5f), pt(13.5f, 15.5f, 10f, 19f), pt(8f, 19f, 6f, 19f))
        val right = listOf(pt(13.5f, 8.5f, 14f, 5f), pt(19f, 12f, 18f, 5f), pt(19f, 12f, 18f, 19f), pt(13.5f, 15.5f, 14f, 19f))
        for (q in listOf(left, right)) {
            val path = Path().apply {
                moveTo(q[0].x, q[0].y)
                for (i in 1 until q.size) lineTo(q[i].x, q[i].y)
                close()
            }
            drawPath(path, tint)
        }
    }
}

/**
 * A download control: arrow, then a ring that fills with progress, then a check
 * that pops in when it's done. [progress] is null when nothing is downloading.
 */
@Composable
fun DownloadGlyph(
    done: Boolean, progress: Float?, modifier: Modifier = Modifier,
    idle: Color = Dim, size: Dp = 24.dp, partial: Boolean = false,
) {
    val reduce = reducedMotion()
    val state = when { progress != null -> 1; done -> 2; else -> 0 }
    AnimatedContent(
        targetState = state,
        transitionSpec = {
            if (reduce) fadeIn(snap()) togetherWith fadeOut(snap())
            else (scaleIn(initialScale = 0.4f, animationSpec = spring(dampingRatio = 0.55f, stiffness = Spring.StiffnessMedium)) +
                fadeIn(tween(150))) togetherWith (scaleOut(targetScale = 0.6f, animationSpec = tween(150)) + fadeOut(tween(150)))
        },
        modifier = modifier,
        label = "download",
    ) { s ->
        when (s) {
            1 -> {
                val p by animateFloatAsState(
                    (progress ?: 0f).coerceIn(0f, 1f),
                    if (reduce) snap() else tween(250), label = "dlProgress",
                )
                val pct = ((progress ?: 0f) * 100).toInt()
                Box(Modifier.size(size).semantics { contentDescription = "Downloading, $pct%" }, contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(
                        progress = { p }, modifier = Modifier.size(size - 2.dp), color = Accent,
                        strokeWidth = 2.5.dp, trackColor = CardHigh,
                    )
                }
            }
            2 -> Icon(Icons.Rounded.DownloadDone, "Downloaded", tint = Accent, modifier = Modifier.size(size))
            else -> Icon(Icons.Rounded.Download, if (partial) "Download the rest" else "Download",
                tint = idle, modifier = Modifier.size(size))
        }
    }
}

/** Shuffle / repeat style toggle icon: colour fades to the accent and it grows a touch while on. */
@Composable
fun ToggleIcon(
    icon: ImageVector, description: String, on: Boolean, modifier: Modifier = Modifier,
    idle: Color = Dim, size: Dp = 24.dp,
) {
    val reduce = reducedMotion()
    val tint by animateColorAsState(if (on) Accent else idle, if (reduce) snap() else tween(200), label = "toggleTint")
    val s by animateFloatAsState(
        if (on) 1.12f else 1f,
        if (reduce) snap() else spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMedium),
        label = "toggleScale",
    )
    Icon(icon, description, tint = tint, modifier = modifier.size(size).graphicsLayer { scaleX = s; scaleY = s })
}

/** The big round orange Play used at the top of playlists, artists and mixes. */
@Composable
fun PlayAction(
    onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true,
    description: String = "Play", size: Dp = ActionSize.Play, iconModifier: Modifier = Modifier,
    iconSize: Dp = ActionSize.PlayIcon,
) {
    val press = remember { MutableInteractionSource() }
    FilledIconButton(
        onClick = onClick, enabled = enabled, interactionSource = press, shape = CircleShape,
        colors = IconButtonDefaults.filledIconButtonColors(
            containerColor = Accent, contentColor = Color.Black,
            disabledContainerColor = CardHigh, disabledContentColor = Faint,
        ),
        modifier = modifier.size(size).pressScale(press, 0.88f),
    ) {
        Icon(Icons.Rounded.PlayArrow, description, modifier = iconModifier.size(iconSize))
    }
}

/** A round outlined icon action (shuffle, save, download...) that sits next to [PlayAction]. */
@Composable
fun RoundAction(
    onClick: () -> Unit, description: String, modifier: Modifier = Modifier, enabled: Boolean = true,
    size: Dp = ActionSize.Touch, icon: ImageVector? = null, iconModifier: Modifier = Modifier,
    content: (@Composable () -> Unit)? = null,
) {
    val press = remember { MutableInteractionSource() }
    OutlinedIconButton(
        onClick = onClick, enabled = enabled, interactionSource = press, shape = CircleShape,
        border = BorderStroke(1.dp, if (enabled) Faint else CardHigh),
        colors = IconButtonDefaults.outlinedIconButtonColors(contentColor = Fg, disabledContentColor = Faint),
        modifier = modifier.size(size).pressScale(press, 0.88f),
    ) {
        if (content != null) content()
        else if (icon != null) Icon(icon, description, modifier = iconModifier.size(ActionSize.Icon))
    }
}

/** "Play all" for a Home shelf header: a 48dp orange play, icon only. */
@Composable
fun ShelfPlayAll(onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    PlayAction(onClick = onClick, enabled = enabled, description = "Play all",
        size = ActionSize.Touch, iconSize = ActionSize.Icon, modifier = modifier)
}
