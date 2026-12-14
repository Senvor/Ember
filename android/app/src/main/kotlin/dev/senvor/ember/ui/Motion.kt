package dev.senvor.ember.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/** Shrinks a little while pressed and springs back, so taps feel physical. */
fun Modifier.pressScale(source: MutableInteractionSource, pressed: Float = 0.94f): Modifier = composed {
    val down by source.collectIsPressedAsState()
    val s by animateFloatAsState(
        if (down) pressed else 1f,
        spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMedium),
        label = "press"
    )
    graphicsLayer { scaleX = s; scaleY = s }
}

/** Items that already played their entrance, so scrolling back never blanks them again. */
private val entered = java.util.Collections.synchronizedSet(HashSet<Any>())

/**
 * Fades and lifts into place when it first appears; `index` staggers a list.
 * With a `key`, an item animates once per app session; later appearances
 * (fast scrolling, coming back to a tab) show instantly.
 */
fun Modifier.enterRise(index: Int = 0, distance: Int = 18, key: Any? = null): Modifier = composed {
    val px = with(LocalDensity.current) { distance.dp.toPx() }
    val done = key != null && key in entered
    val a = remember { Animatable(if (done) 1f else 0f) }
    LaunchedEffect(Unit) {
        if (a.value < 1f) {
            delay((index.coerceIn(0, 5) * 30).toLong())
            a.animateTo(1f, tween(260, easing = FastOutSlowInEasing))
        }
        if (key != null) entered.add(key)
    }
    graphicsLayer {
        alpha = 0.25f + 0.75f * a.value
        translationY = (1f - a.value) * px
    }
}
