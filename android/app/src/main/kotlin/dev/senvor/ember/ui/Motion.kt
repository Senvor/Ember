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

/**
 * True when the user turned animations off (Settings > Accessibility > Remove
 * animations, or Developer options > Animator duration scale = off). Every
 * flourish below checks it and shows the end state at once.
 */
@Composable
fun reducedMotion(): Boolean {
    val ctx = androidx.compose.ui.platform.LocalContext.current
    return remember {
        runCatching {
            android.provider.Settings.Global.getFloat(
                ctx.contentResolver, android.provider.Settings.Global.ANIMATOR_DURATION_SCALE, 1f
            ) == 0f
        }.getOrDefault(false)
    }
}

/** Shrinks a little while pressed and springs back, so taps feel physical. */
fun Modifier.pressScale(source: MutableInteractionSource, pressed: Float = 0.97f): Modifier = composed {
    if (reducedMotion()) return@composed Modifier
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
    if (reducedMotion()) return@composed Modifier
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

/** Spins continuously while [active], then eases to a full turn and rests. Used on the Refresh icon. */
fun Modifier.spinWhile(active: Boolean): Modifier = composed {
    if (reducedMotion()) return@composed Modifier
    val r = remember { Animatable(0f) }
    LaunchedEffect(active) {
        if (active) {
            while (true) r.animateTo(r.value + 360f, tween(650, easing = androidx.compose.animation.core.LinearEasing))
        } else if (r.value % 360f != 0f) {
            r.animateTo(kotlin.math.ceil(r.value / 360f) * 360f, spring(dampingRatio = 0.7f, stiffness = Spring.StiffnessLow))
            r.snapTo(0f)
        }
    }
    graphicsLayer { rotationZ = r.value }
}

/** Turns by [degrees] every time [key] changes (skips the first composition). */
fun Modifier.turnOnChange(key: Any?, degrees: Float = 360f): Modifier = composed {
    if (reducedMotion()) return@composed Modifier
    val r = remember { Animatable(0f) }
    val first = remember { booleanArrayOf(true) }
    LaunchedEffect(key) {
        if (first[0]) { first[0] = false; return@LaunchedEffect }
        r.animateTo(r.value + degrees, spring(dampingRatio = 0.65f, stiffness = Spring.StiffnessMediumLow))
    }
    graphicsLayer { rotationZ = r.value }
}

/** Swells and springs back every time [key] changes, like a little heartbeat. */
fun Modifier.popOnChange(key: Any?, peak: Float = 1.3f): Modifier = composed {
    if (reducedMotion()) return@composed Modifier
    val s = remember { Animatable(1f) }
    val first = remember { booleanArrayOf(true) }
    LaunchedEffect(key) {
        if (first[0]) { first[0] = false; return@LaunchedEffect }
        s.animateTo(peak, tween(90))
        s.animateTo(1f, spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessMedium))
    }
    graphicsLayer { scaleX = s.value; scaleY = s.value }
}

/** A quick side-to-side shake every time [key] changes. */
fun Modifier.wiggleOnChange(key: Any?): Modifier = composed {
    if (reducedMotion()) return@composed Modifier
    val r = remember { Animatable(0f) }
    val first = remember { booleanArrayOf(true) }
    LaunchedEffect(key) {
        if (first[0]) { first[0] = false; return@LaunchedEffect }
        for (d in floatArrayOf(-16f, 13f, -9f, 5f)) r.animateTo(d, tween(55))
        r.animateTo(0f, spring(dampingRatio = 0.5f))
    }
    graphicsLayer { rotationZ = r.value }
}
