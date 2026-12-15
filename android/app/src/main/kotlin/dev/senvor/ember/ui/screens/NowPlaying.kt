package dev.senvor.ember.ui.screens

import dev.senvor.ember.ui.spinWhile
import dev.senvor.ember.ui.turnOnChange
import dev.senvor.ember.ui.wiggleOnChange
import dev.senvor.ember.ui.popOnChange
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.animation.core.animate
import kotlinx.coroutines.Job
import dev.senvor.ember.ui.forBackdrop
import dev.senvor.ember.ui.theme.Fg
import dev.senvor.ember.ui.theme.OnGlass
import dev.senvor.ember.ui.theme.OnGlassTrack
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.SizeTransform
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.material3.ripple
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.graphics.graphicsLayer
import dev.senvor.ember.ui.pressScale
import kotlinx.coroutines.launch
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.basicMarquee
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Bedtime
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.Lyrics
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.DownloadDone
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Radio
import androidx.compose.material.icons.rounded.Repeat
import androidx.compose.material.icons.rounded.RepeatOne
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material.icons.rounded.SkipNext
import androidx.compose.material.icons.rounded.SkipPrevious
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.zIndex
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.data.formatTime
import dev.senvor.ember.data.parseDuration
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.QueueIcon
import dev.senvor.ember.ui.rememberArtColor
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Bg
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Mono
import kotlin.math.roundToInt
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.runtime.Stable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Outline
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import kotlinx.coroutines.CoroutineScope
import dev.senvor.ember.ui.theme.Card

/** Height the collapsed player takes above the bottom bar: a 60dp card plus a little air. */
val MiniPlayerHeight: Dp = 68.dp
private val MiniCardTop = 4.dp
private val MiniCardHeight = 60.dp
private val MiniInset = 8.dp
private val MiniArt = 44.dp

private fun mix(a: Float, b: Float, t: Float) = a + (b - a) * t
private fun ramp(p: Float, from: Float, to: Float) = ((p - from) / (to - from)).coerceIn(0f, 1f)

/**
 * The miniplayer and full-screen Now Playing are one surface. [progress] runs from
 * 0 (the mini card above the bottom bar) to 1 (full screen) and follows the finger;
 * letting go springs it open or closed by distance and speed, like YouTube Music.
 * Everything on screen is drawn from this one number, so nothing pops in.
 */
@Stable
class PlayerSheetState(initial: Float, private val scope: CoroutineScope) {
    var progress by mutableFloatStateOf(initial.coerceIn(0f, 1f))
        private set
    /** Pixels between collapsed and expanded: set by the layout. */
    var travel by mutableFloatStateOf(1f)
    private var job: Job? = null

    val isAnimating: Boolean get() = job?.isActive == true

    fun dragBy(dy: Float) {
        job?.cancel()
        progress = (progress - dy / travel.coerceAtLeast(1f)).coerceIn(0f, 1f)
    }

    /** Let go: open or closed by how far and how fast. [velocity] is px/s, down positive. */
    fun settle(velocity: Float = 0f) {
        val target = when {
            velocity < -900f -> 1f
            velocity > 900f -> 0f
            progress > 0.5f -> 1f
            else -> 0f
        }
        animateTo(target, -velocity / travel.coerceAtLeast(1f))
    }

    fun expand() = animateTo(1f)
    fun collapse() = animateTo(0f)

    fun snapTo(value: Float) { job?.cancel(); progress = value.coerceIn(0f, 1f) }

    private fun animateTo(target: Float, velocity: Float = 0f) {
        job?.cancel()
        job = scope.launch {
            animate(progress, target, velocity,
                spring(dampingRatio = 0.86f, stiffness = Spring.StiffnessMediumLow)) { v, _ ->
                progress = v.coerceIn(0f, 1f)
            }
        }
    }
}

/**
 * The "Up next" queue inside full-screen Now Playing, built like [PlayerSheetState]:
 * [progress] runs 0 (closed) to 1 (open), follows the finger 1:1 over [travel] pixels,
 * and letting go springs it open or closed by distance and speed, carrying the
 * finger's velocity into the spring so it never stops dead and restarts.
 */
@Stable
class QueueSheetState(private val scope: CoroutineScope) {
    var progress by mutableFloatStateOf(0f)
        private set
    /** Pixels between closed and open: the sheet's own height, set by the layout. */
    var travel by mutableFloatStateOf(1f)
    private var job: Job? = null
    private var startedOpen = false

    fun dragStarted() { job?.cancel(); startedOpen = progress > 0.5f }

    fun dragBy(dy: Float) {
        job?.cancel()
        progress = (progress - dy / travel.coerceAtLeast(1f)).coerceIn(0f, 1f)
    }

    /** Let go. [velocity] is px/s, down positive. A flick decides; otherwise distance does,
     *  with a little hysteresis so a short pull from either end falls back where it was. */
    fun settle(velocity: Float = 0f) {
        val target = when {
            velocity < -700f -> 1f
            velocity > 700f -> 0f
            startedOpen -> if (progress > 0.7f) 1f else 0f
            else -> if (progress > 0.25f) 1f else 0f
        }
        animateTo(target, -velocity / travel.coerceAtLeast(1f))
    }

    fun open() { startedOpen = progress > 0.5f; animateTo(1f) }
    fun close() { startedOpen = progress > 0.5f; animateTo(0f) }
    fun snapTo(v: Float) { job?.cancel(); progress = v.coerceIn(0f, 1f) }

    private fun animateTo(target: Float, velocity: Float = 0f) {
        job?.cancel()
        job = scope.launch {
            animate(progress, target, velocity,
                spring(dampingRatio = 0.86f, stiffness = Spring.StiffnessMediumLow)) { v, _ ->
                progress = v.coerceIn(0f, 1f)
            }
        }
    }
}

/** Clip for the sheet: the rounded mini card at 0, the whole screen at 1. */
private class SheetShape(
    private val p: Float, private val insetPx: Float, private val topPx: Float,
    private val miniBottomPx: Float, private val radiusPx: Float,
) : Shape {
    override fun createOutline(size: Size, layoutDirection: LayoutDirection, density: Density): Outline {
        val inset = insetPx * (1f - p)
        val top = topPx * (1f - p)
        val bottom = mix(miniBottomPx, size.height, p)
        val r = radiusPx * (1f - p)
        return Outline.Rounded(RoundRect(inset, top, size.width - inset, bottom, CornerRadius(r, r)))
    }
}

/** Where a child sits inside the sheet, measured once per layout (not per frame). */
private class Spot {
    var x by mutableFloatStateOf(0f)
    var y by mutableFloatStateOf(0f)
    var w by mutableFloatStateOf(0f)
    var h by mutableFloatStateOf(0f)
    val known get() = w > 0f
}

private class SheetCoords { var root: LayoutCoordinates? = null }

private fun Modifier.measureIn(root: SheetCoords, spot: Spot): Modifier = onGloballyPositioned { c ->
    val r = root.root ?: return@onGloballyPositioned
    if (!r.isAttached || !c.isAttached) return@onGloballyPositioned
    val pos = runCatching { r.localPositionOf(c, Offset.Zero) }.getOrNull() ?: return@onGloballyPositioned
    spot.x = pos.x; spot.y = pos.y
    spot.w = c.size.width.toFloat(); spot.h = c.size.height.toFloat()
}

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun PlayerSheet(
    vm: EmberViewModel,
    state: PlayerSheetState,
    share: (Track) -> Unit,
    /** Height of the bottom navigation bar the mini card sits on, insets included. */
    bottomBar: Dp,
    modifier: Modifier = Modifier,
) {
    val p by vm.player.collectAsStateWithLifecycle()
    val t = p.current ?: return
    val settings by vm.settings.collectAsStateWithLifecycle()
    val raw = rememberArtColor(t.bigArt)
    // Clamped so the backdrop is never near-black or bright: light text and
    // icons stay readable on it (see forBackdrop).
    val tint = raw.forBackdrop()
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current

    // The "Up next" sheet inside full screen: 0 closed .. 1 open.
    val qs = remember { QueueSheetState(scope) }
    val settleQueue: (Float) -> Unit = { to -> if (to >= 0.5f) qs.open() else qs.close() }

    val expanded by remember { derivedStateOf { state.progress > 0.5f } }
    val showMini by remember { derivedStateOf { state.progress < 0.98f } }
    val queueOpen by remember { derivedStateOf { qs.progress > 0f } }
    // Collapsing the player always closes the queue first.
    LaunchedEffect(expanded) { if (!expanded && qs.progress > 0f) qs.close() }

    // Back: close the queue first, then shrink the player back into the mini card.
    BackHandler(enabled = expanded) { state.collapse() }
    BackHandler(enabled = queueOpen) { qs.close() }

    // Kept across rotation and process death, like which tab is open.
    var showLyrics by rememberSaveable { mutableStateOf(false) }
    val coords = remember { SheetCoords() }
    val cover = remember { Spot() }
    val title = remember { Spot() }
    val miniX = with(density) { (MiniInset + 8.dp).toPx() }
    val miniY = with(density) { (MiniCardTop + 8.dp).toPx() }
    val miniArt = with(density) { MiniArt.toPx() }
    val miniTitleX = miniX + miniArt + with(density) { 12.dp.toPx() }
    val insetPx = with(density) { MiniInset.toPx() }
    val topPx = with(density) { MiniCardTop.toPx() }
    val miniBottomPx = with(density) { (MiniCardTop + MiniCardHeight).toPx() }
    val radiusPx = with(density) { 14.dp.toPx() }
    val lift = with(density) { 40.dp.toPx() }

    // Drag: which thing the finger moves is decided by the first movement and kept
    // until it lifts, so the queue and the player never fight over one swipe.
    var mode by remember { mutableIntStateOf(0) } // 0 undecided, 1 player, 2 queue
    var sheetH by remember { mutableFloatStateOf(1f) }
    val drag = rememberDraggableState { dy ->
        if (mode == 0) {
            // An open (or opening) queue owns the swipe; on a fully open player an upward
            // swipe starts pulling the queue, and anything else moves the player itself,
            // so a swipe down with the queue closed still collapses the player.
            mode = if (qs.progress > 0f || (state.progress >= 0.999f && dy < 0f)) 2 else 1
            if (mode == 2) qs.dragStarted()
        }
        if (mode == 2) qs.dragBy(dy) else state.dragBy(dy)
    }

    val artScale by animateFloatAsState(
        if (p.isPlaying || p.buffering) 1f else 0.86f,
        spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessLow),
        label = "artScale"
    )

    BoxWithConstraints(modifier.fillMaxSize()) {
        val fullH = constraints.maxHeight.toFloat()
        val bottomPx = with(density) { (bottomBar + MiniPlayerHeight).toPx() }
        SideEffect { sheetH = fullH; state.travel = (fullH - bottomPx).coerceAtLeast(1f); qs.travel = fullH * 0.9f }
        val sheetHdp = maxHeight * 0.9f
        Box(
            Modifier.fillMaxSize()
                .graphicsLayer {
                    val f = state.progress
                    translationY = (1f - f) * state.travel
                    shape = SheetShape(f, insetPx, topPx, miniBottomPx, radiusPx)
                    clip = true
                }
                .onGloballyPositioned { coords.root = it }
                .draggable(
                    drag, Orientation.Vertical,
                    onDragStarted = { mode = 0 },
                    onDragStopped = { v ->
                        if (mode == 2) qs.settle(v) else state.settle(v)
                        mode = 0
                    },
                )
                .semantics { stateDescription = if (expanded) "expanded" else "collapsed" }
                .testTag("playerSheet")
        ) {
            // Mini card look underneath; it fades as the full backdrop fades in.
            Box(
                Modifier.fillMaxSize()
                    .graphicsLayer { alpha = 1f - ramp(state.progress, 0f, 0.6f) }
                    .background(Brush.horizontalGradient(listOf(raw.copy(alpha = 0.35f), Card)))
                    .background(Color(0xFF1E1E1E).copy(alpha = 0.55f))
            )
            // Full-screen backdrop: glass, cover tint and a scrim under the controls.
            Box(Modifier.fillMaxSize().graphicsLayer { alpha = ramp(state.progress, 0f, 0.6f) }.background(Bg)) {
                if (settings.glass && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    Art(t.bigArt, Modifier.fillMaxSize().blur(70.dp), corner = 0.dp)
                    // keeps a bright cover from washing out the text
                    Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.28f)))
                }
                Box(Modifier.fillMaxSize().background(
                    Brush.verticalGradient(listOf(tint.copy(alpha = 0.55f), Bg.copy(alpha = 0.82f), Bg))))
                Box(Modifier.fillMaxSize().background(
                    Brush.verticalGradient(0.45f to Color.Transparent, 1f to Color.Black.copy(alpha = 0.38f))))
            }

            // Full-screen player. It stays composed so the first frame of a drag is
            // already laid out; while collapsed it is hidden from touch and TalkBack.
            // As the queue rises the player recedes with it: it shrinks a little, fades and
            // moves up, all read from the queue's progress in the draw layer (no recomposition).
            Box(
                Modifier.fillMaxSize()
                    .graphicsLayer {
                        val q = qs.progress
                        val sc = 1f - 0.08f * q
                        scaleX = sc; scaleY = sc
                        alpha = 1f - 0.65f * q
                        translationY = -q * lift * 2.5f
                        transformOrigin = TransformOrigin(0.5f, 0.3f)
                    }
                    .then(if (expanded) Modifier.testTag("nowPlaying") else Modifier.clearAndSetSemantics { })
            ) {
                FullPlayer(
                    vm = vm, t = t, state = state, coords = coords, cover = cover, title = title,
                    miniTitleX = miniTitleX, miniTitleY = miniY, lift = lift, tint = tint,
                    artScale = artScale, share = share, onQueue = { settleQueue(1f) },
                    showLyrics = showLyrics, onLyrics = { showLyrics = it },
                )
            }

            // The cover that travels between the mini thumbnail and the big cover.
            if (cover.known) {
                val wDp = with(density) { cover.w.toDp() }
                val hDp = with(density) { cover.h.toDp() }
                val miniCorner = with(density) { 8.dp.toPx() }
                val bigCorner = with(density) { 18.dp.toPx() }
                Art(
                    t.bigArt,
                    Modifier
                        .offset { IntOffset(cover.x.roundToInt(), cover.y.roundToInt()) }
                        .size(wDp, hDp)
                        .graphicsLayer {
                            val f = state.progress
                            val moving = f > 0.001f && f < 0.999f
                            // With lyrics showing there is no big cover to land on, so it fades as it grows.
                            alpha = if (moving) (if (showLyrics) 1f - ramp(f, 0.2f, 0.7f) else 1f) else 0f
                            transformOrigin = TransformOrigin(0f, 0f)
                            val s = mix(miniArt / cover.w, artScale, f).coerceAtLeast(0.01f)
                            scaleX = s; scaleY = s
                            translationX = mix(miniX - cover.x, cover.w * (1f - artScale) / 2f, f)
                            translationY = mix(miniY - cover.y, cover.h * (1f - artScale) / 2f, f)
                            // Corners drawn before the scale, so divide to keep them looking right.
                            shape = RoundedCornerShape(mix(miniCorner, bigCorner, f) / s)
                            clip = true
                        },
                    corner = 0.dp,
                )
            }

            // The mini card's own content, on top while collapsed.
            if (showMini) {
                MiniContent(vm, t, p, state, raw,
                    Modifier.fillMaxWidth().padding(top = MiniCardTop, start = MiniInset, end = MiniInset)
                        .height(MiniCardHeight))
            }

            // Up next: dim the player as the sheet rises; tap the dim part to close.
            if (queueOpen) {
                Box(
                    Modifier.fillMaxSize()
                        .graphicsLayer { alpha = qs.progress }
                        .background(Color.Black.copy(alpha = 0.55f))
                        .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { settleQueue(0f) }
                )
                QueueSheet(
                    p = p,
                    progress = qs.progress,
                    sheetHeightPx = fullH * 0.9f,
                    tint = tint,
                    onDragStart = qs::dragStarted,
                    onDrag = qs::dragBy,
                    onRelease = qs::settle,
                    onSettle = settleQueue,
                    onJump = vm::jumpTo,
                    onMove = vm::move,
                    onRemove = vm::removeAt,
                    onClearUpcoming = vm::clearUpcoming,
                    modifier = Modifier.align(Alignment.BottomCenter).height(sheetHdp)
                        .graphicsLayer { translationY = (1f - qs.progress) * fullH * 0.9f },
                    current = { qs.progress },
                )
            }
        }
    }
}


@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
private fun FullPlayer(
    vm: EmberViewModel,
    t: Track,
    state: PlayerSheetState,
    coords: SheetCoords,
    cover: Spot,
    title: Spot,
    miniTitleX: Float,
    miniTitleY: Float,
    lift: Float,
    tint: Color,
    artScale: Float,
    share: (Track) -> Unit,
    onQueue: () -> Unit,
    showLyrics: Boolean,
    onLyrics: (Boolean) -> Unit,
) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val downloading by vm.downloading.collectAsStateWithLifecycle()
    val sleep by vm.sleep.collectAsStateWithLifecycle()
    val likedSongs by vm.liked.collectAsStateWithLifecycle()
    // Lyrics poll the position fast; only while the player is actually open.
    val open by remember { derivedStateOf { state.progress > 0.02f } }

    // Controls fade in over the second half of the expansion and settle upwards.
    val controls = Modifier.graphicsLayer {
        val f = ramp(state.progress, 0.45f, 1f)
        alpha = f
        translationY = (1f - f) * lift
    }

    Column(
        Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Row(
            // zIndex: the top bar always wins taps over anything drawn near it.
            Modifier.fillMaxWidth().zIndex(1f).padding(top = 4.dp).graphicsLayer { alpha = ramp(state.progress, 0.55f, 1f) },
            verticalAlignment = Alignment.CenterVertically
        ) {
            IconButton(onClick = { state.collapse() }, modifier = Modifier.offset(x = (-12).dp).testTag("collapse")) {
                Icon(Icons.Rounded.KeyboardArrowDown, "Close", tint = Fg, modifier = Modifier.size(32.dp))
            }
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                Text("PLAYING FROM QUEUE", style = MaterialTheme.typography.labelSmall, color = OnGlass, letterSpacing = 1.2.sp)
                Text("${p.index + 1} of ${p.queue.size}", style = MaterialTheme.typography.labelMedium, color = Fg)
            }
            SleepButton(sleep, vm::setSleep, Modifier.offset(x = 12.dp))
        }

        Spacer(Modifier.height(12.dp))
        // The cover, or the lyrics in the same space
        Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
            AnimatedContent(
                targetState = showLyrics && open,
                transitionSpec = {
                    (fadeIn(tween(260)) + scaleIn(initialScale = 0.94f)) togetherWith
                        (fadeOut(tween(180)) + scaleOut(targetScale = 0.96f))
                },
                label = "artOrLyrics",
            ) { lyricsOn ->
                if (lyricsOn) {
                    LyricsView(vm, t, p.positionMs, Modifier.fillMaxSize())
                } else Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    AnimatedContent(
                        targetState = p.index to t,
                        contentKey = { it.second.id },
                        transitionSpec = {
                            val dir = if (targetState.first >= initialState.first) 1 else -1
                            (slideInHorizontally(spring(dampingRatio = 0.8f, stiffness = Spring.StiffnessMediumLow)) { w -> dir * w } +
                                fadeIn(tween(250))) togetherWith
                                (slideOutHorizontally(tween(280)) { w -> -dir * w / 2 } + fadeOut(tween(200)) +
                                    scaleOut(targetScale = 0.9f))
                        },
                        label = "art",
                    ) { (_, shown) ->
                        var swipe by remember { mutableFloatStateOf(0f) }
                        BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                          // A square that always fits. fillMaxWidth().aspectRatio(1f) grew past a
                          // short space and spilled over the top bar, where the cover's touch area
                          // swallowed taps on the collapse chevron.
                          val side = minOf(maxWidth, maxHeight)
                          // Measured on a plain box, so the cover's own transforms never feed back in.
                          Box(Modifier.size(side)
                              .then(if (shown.id == t.id) Modifier.measureIn(coords, cover) else Modifier)) {
                            Art(
                                shown.bigArt,
                                Modifier.fillMaxSize()
                                    .pointerInput(Unit) {
                                        detectHorizontalDragGestures(
                                            onDragEnd = {
                                                when {
                                                    swipe < -160f -> vm.next()
                                                    swipe > 160f -> vm.previous()
                                                }
                                                swipe = 0f
                                            },
                                            onDragCancel = { swipe = 0f },
                                        ) { _, dx -> swipe += dx }
                                    }
                                    // Hidden while the travelling cover is on screen, so there is only ever one.
                                    .graphicsLayer {
                                        alpha = if (state.progress < 0.999f) 0f else 1f
                                        translationX = swipe * 0.5f; rotationZ = swipe / 90f
                                    }
                                    .graphicsLayer { scaleX = artScale; scaleY = artScale }
                                    .shadow(28.dp, RoundedCornerShape(18.dp), ambientColor = tint, spotColor = tint),
                                corner = 18.dp
                            )
                          }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(16.dp))

        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
          Box(Modifier.weight(1f).measureIn(coords, title)) {
            AnimatedContent(
                targetState = t,
                contentKey = { it.id },
                transitionSpec = {
                    (fadeIn(tween(260, delayMillis = 80)) + slideInVertically(tween(300)) { h -> h / 3 }) togetherWith
                        fadeOut(tween(150)) using SizeTransform(clip = false)
                },
                modifier = Modifier
                    // Title and artist travel from where they sit in the mini card.
                    .graphicsLayer {
                        val f = state.progress
                        transformOrigin = TransformOrigin(0f, 0f)
                        val s = mix(0.62f, 1f, f)
                        scaleX = s; scaleY = s
                        if (title.known) {
                            translationX = (1f - f) * (miniTitleX - title.x)
                            translationY = (1f - f) * (miniTitleY - title.y)
                        }
                        alpha = ramp(f, 0.35f, 0.9f)
                    },
                label = "titles",
            ) { shown ->
                Column {
                    Text(shown.title, style = MaterialTheme.typography.headlineSmall, maxLines = 1, color = Fg,
                        modifier = Modifier.basicMarquee())
                    Text(shown.artist, style = MaterialTheme.typography.titleMedium, color = OnGlass, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                }
            }
          }
            val liked = likedSongs.any { it.id == t.id }
            Row(controls, verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = { vm.toggleLike(t) }, modifier = Modifier.testTag("like")) {
                    Icon(if (liked) Icons.Rounded.Favorite else Icons.Rounded.FavoriteBorder,
                        if (liked) "Unlike" else "Like", tint = if (liked) Accent else OnGlass,
                        modifier = Modifier.popOnChange(liked, 1.4f))
                }
                val prog = downloading[t.id]
                when {
                    prog != null -> CircularProgressIndicator(progress = { prog }, color = Accent,
                        strokeWidth = 2.5.dp, modifier = Modifier.padding(12.dp).size(24.dp))
                    t.id in saved -> IconButton(onClick = {}) { Icon(Icons.Rounded.DownloadDone, "Saved", tint = Accent, modifier = Modifier.popOnChange(t.id in saved, 1.45f)) }
                    else -> IconButton(onClick = { vm.download(t) }) { Icon(Icons.Rounded.Download, "Download", tint = OnGlass) }
                }
            }
        }

        Column(controls) {
            Spacer(Modifier.height(14.dp))
            Seekbar(p.positionMs, p.durationMs.takeIf { it > 0 } ?: (parseDuration(t.duration) * 1000), vm::seekTo)

            Row(
                Modifier.fillMaxWidth().padding(top = 6.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(onClick = vm::toggleShuffle) {
                    Icon(Icons.Rounded.Shuffle, "Shuffle", tint = if (p.shuffle) Accent else OnGlass, modifier = Modifier.wiggleOnChange(p.shuffle).popOnChange(p.shuffle, 1.2f))
                }
                val prevPress = remember { MutableInteractionSource() }
                IconButton(onClick = vm::previous, interactionSource = prevPress,
                    modifier = Modifier.size(56.dp).pressScale(prevPress, 0.85f)) {
                    Icon(Icons.Rounded.SkipPrevious, "Previous", tint = Fg, modifier = Modifier.size(38.dp))
                }
                val playPress = remember { MutableInteractionSource() }
                Box(
                    Modifier.size(76.dp).pressScale(playPress, 0.88f)
                        .shadow(14.dp, CircleShape, ambientColor = Accent, spotColor = Accent)
                        .clip(CircleShape).background(Accent)
                        .clickable(interactionSource = playPress, indication = ripple(), onClick = vm::toggle)
                        .testTag("playPause"),
                    contentAlignment = Alignment.Center
                ) {
                    val st = when { p.buffering -> 2; p.isPlaying -> 1; else -> 0 }
                    AnimatedContent(
                        targetState = st,
                        transitionSpec = {
                            (scaleIn(initialScale = 0.5f, animationSpec = spring(dampingRatio = 0.6f)) + fadeIn(tween(150))) togetherWith
                                (scaleOut(targetScale = 0.5f) + fadeOut(tween(120)))
                        },
                        label = "playIcon",
                    ) { s ->
                        // Black on fire-orange: 7:1 contrast.
                        when (s) {
                            2 -> CircularProgressIndicator(color = Color.Black, strokeWidth = 3.dp, modifier = Modifier.size(34.dp))
                            1 -> Icon(Icons.Rounded.Pause, "Pause", tint = Color.Black, modifier = Modifier.size(42.dp))
                            else -> Icon(Icons.Rounded.PlayArrow, "Play", tint = Color.Black, modifier = Modifier.size(42.dp))
                        }
                    }
                }
                val nextPress = remember { MutableInteractionSource() }
                IconButton(onClick = vm::next, interactionSource = nextPress,
                    modifier = Modifier.size(56.dp).pressScale(nextPress, 0.85f)) {
                    Icon(Icons.Rounded.SkipNext, "Next", tint = Fg, modifier = Modifier.size(38.dp))
                }
                IconButton(onClick = vm::cycleRepeat) {
                    Icon(if (p.repeat == Player.REPEAT_MODE_ONE) Icons.Rounded.RepeatOne else Icons.Rounded.Repeat,
                        "Repeat", tint = if (p.repeat == Player.REPEAT_MODE_OFF) OnGlass else Accent, modifier = Modifier.turnOnChange(p.repeat))
                }
            }

            p.error?.let {
                Text(it, color = Accent, style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(top = 8.dp).clickable(onClick = vm::dismissError))
            }

            Spacer(Modifier.height(8.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically) {
                var shared by remember { mutableIntStateOf(0) }
                var radio by remember { mutableIntStateOf(0) }
                IconButton(onClick = { shared++; share(t) }) { Icon(Icons.Rounded.Share, "Share", tint = OnGlass, modifier = Modifier.popOnChange(shared)) }
                IconButton(onClick = { radio++; vm.startRadio(t) }) { Icon(Icons.Rounded.Radio, "Start radio", tint = OnGlass, modifier = Modifier.wiggleOnChange(radio)) }
                IconButton(onClick = { onLyrics(!showLyrics) }, modifier = Modifier.testTag("lyricsToggle")) {
                    Icon(Icons.Rounded.Lyrics, if (showLyrics) "Hide lyrics" else "Lyrics",
                        tint = if (showLyrics) Accent else OnGlass, modifier = Modifier.popOnChange(showLyrics, 1.2f))
                }
                IconButton(onClick = onQueue) { Icon(QueueIcon, "Queue", tint = OnGlass) }
            }
            // Up next handle: tap, or swipe up anywhere on the player
            val nextUp = p.queue.getOrNull(p.index + 1)
            Column(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                    .clickable(onClick = onQueue)
                    .padding(top = 2.dp, bottom = 8.dp)
                    .testTag("upNextHandle"),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Box(Modifier.width(36.dp).height(4.dp).clip(RoundedCornerShape(2.dp)).background(OnGlass.copy(alpha = 0.7f)))
                Text(
                    if (nextUp != null) "UP NEXT  ·  ${nextUp.title}" else "UP NEXT",
                    style = MaterialTheme.typography.labelMedium, color = OnGlass, letterSpacing = 1.sp,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(top = 6.dp, start = 24.dp, end = 24.dp)
                )
            }
        }
    }
}

/** What the collapsed card shows: thumbnail, title, play/pause and next. Fades out as the player opens. */
@UnstableApi
@Composable
private fun MiniContent(
    vm: EmberViewModel,
    t: Track,
    p: dev.senvor.ember.ui.PlayerState,
    state: PlayerSheetState,
    tint: Color,
    modifier: Modifier,
) {
    val dur = p.durationMs.takeIf { it > 0 } ?: (parseDuration(t.duration) * 1000)
    val scope = rememberCoroutineScope()
    val dx = remember { Animatable(0f) }
    val back = spring<Float>(dampingRatio = 0.6f, stiffness = Spring.StiffnessMedium)
    Box(
        modifier
            .graphicsLayer {
                val f = state.progress
                alpha = 1f - ramp(f, 0f, 0.3f)
                translationX = dx.value
            }
            // Swipe sideways to skip; up/down drags go to the sheet underneath.
            .pointerInput(Unit) {
                detectHorizontalDragGestures(
                    onDragEnd = {
                        when {
                            dx.value < -140f -> vm.next()
                            dx.value > 140f -> vm.previous()
                        }
                        scope.launch { dx.animateTo(0f, back) }
                    },
                    onDragCancel = { scope.launch { dx.animateTo(0f, back) } },
                ) { _, d -> scope.launch { dx.snapTo(dx.value + d) } }
            }
            .clip(RoundedCornerShape(14.dp))
            .clickable(onClickLabel = "Open player") { state.expand() }
            .testTag("miniPlayer")
    ) {
        Row(Modifier.padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            AnimatedContent(
                targetState = t,
                contentKey = { it.id },
                transitionSpec = {
                    (fadeIn(tween(250)) + slideInVertically(tween(280)) { h -> h / 2 }) togetherWith
                        (fadeOut(tween(160)) + slideOutVertically(tween(280)) { h -> -h / 2 })
                },
                modifier = Modifier.weight(1f),
                label = "miniTrack",
            ) { shown ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    // The travelling cover takes over as soon as the player starts to open.
                    Art(shown.smallArt, Modifier.size(MiniArt).graphicsLayer {
                        alpha = if (state.progress > 0.001f) 0f else 1f
                    }, corner = 8.dp)
                    Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                        Text(shown.title, style = MaterialTheme.typography.titleSmall, color = Fg,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                        // OnGlass, not Dim: the card is tinted by the cover and Dim got too dark on it.
                        Text(shown.artist, style = MaterialTheme.typography.bodySmall, color = OnGlass,
                            maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
            IconButton(onClick = vm::toggle) {
                if (p.buffering) CircularProgressIndicator(Modifier.size(22.dp), color = Accent, strokeWidth = 2.dp)
                else AnimatedContent(
                    targetState = p.isPlaying,
                    transitionSpec = {
                        (scaleIn(initialScale = 0.4f, animationSpec = spring(dampingRatio = 0.55f)) + fadeIn(tween(120))) togetherWith
                            (scaleOut(targetScale = 0.4f) + fadeOut(tween(100)))
                    },
                    label = "miniPlayIcon",
                ) { playing ->
                    Icon(if (playing) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                        if (playing) "Pause" else "Play", tint = Fg, modifier = Modifier.size(30.dp))
                }
            }
            var skips by remember { mutableIntStateOf(0) }
            IconButton(onClick = { skips++; vm.next() }) {
                Icon(Icons.Rounded.SkipNext, "Next", tint = Fg, modifier = Modifier.popOnChange(skips, 1.25f))
            }
        }
        val target = if (dur > 0) (p.positionMs.toFloat() / dur).coerceIn(0f, 1f) else 0f
        // Glide between position ticks instead of jumping once a second.
        val frac by animateFloatAsState(target, tween(if (p.isPlaying) 1000 else 200, easing = LinearEasing), label = "miniProg")
        Box(
            Modifier.align(Alignment.BottomStart).padding(horizontal = 14.dp)
                .fillMaxWidth(frac)
                .height(2.dp).background(Accent)
        )
    }
}
@Composable
private fun Seekbar(position: Long, duration: Long, onSeek: (Long) -> Unit) {
    var dragging by remember { mutableStateOf<Float?>(null) }
    val frac = if (duration > 0) (position.toFloat() / duration).coerceIn(0f, 1f) else 0f
    Column(Modifier.fillMaxWidth()) {
        Slider(
            value = dragging ?: frac,
            onValueChange = { dragging = it },
            onValueChangeFinished = {
                dragging?.let { onSeek((it * duration).toLong()) }
                dragging = null
            },
            colors = SliderDefaults.colors(
                thumbColor = Color.White, activeTrackColor = Accent,
                inactiveTrackColor = OnGlassTrack
            ),
            modifier = Modifier.fillMaxWidth().height(28.dp)
        )
        Row(Modifier.fillMaxWidth()) {
            val shown = dragging?.let { (it * duration).toLong() } ?: position
            Text(formatTime(shown), fontFamily = Mono, fontSize = 12.sp, color = OnGlass)
            Spacer(Modifier.weight(1f))
            Text(if (duration > 0) formatTime(duration) else "--:--", fontFamily = Mono, fontSize = 12.sp, color = OnGlass)
        }
    }
}

@Composable
private fun SleepButton(sleep: Long, onSet: (Int) -> Unit, modifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        IconButton(onClick = { open = true }) {
            Icon(Icons.Rounded.Bedtime, "Sleep timer", tint = if (sleep != 0L) Accent else OnGlass, modifier = Modifier.wiggleOnChange(sleep != 0L))
        }
        DropdownMenu(open, onDismissRequest = { open = false }) {
            Text("Sleep timer", style = MaterialTheme.typography.labelMedium, color = Dim,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
            listOf(15, 30, 45, 60).forEach { m ->
                DropdownMenuItem(text = { Text("$m minutes") }, onClick = { open = false; onSet(m) })
            }
            DropdownMenuItem(text = { Text("End of this song") }, onClick = { open = false; onSet(-1) })
            if (sleep != 0L) {
                DropdownMenuItem(text = { Text("Turn off", color = Accent) }, onClick = { open = false; onSet(0) })
            }
        }
    }
}
