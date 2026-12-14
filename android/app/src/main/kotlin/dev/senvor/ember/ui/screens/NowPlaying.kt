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

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun NowPlaying(
    vm: EmberViewModel,
    onClose: () -> Unit,
    share: (Track) -> Unit,
) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val downloading by vm.downloading.collectAsStateWithLifecycle()
    val sleep by vm.sleep.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle()
    val likedSongs by vm.liked.collectAsStateWithLifecycle()
    val t = p.current
    if (t == null) {
        androidx.compose.runtime.LaunchedEffect(Unit) { onClose() }
        return
    }
    // Clamped so the backdrop is never near-black or bright: light text and
    // icons stay readable on it (see forBackdrop).
    val tint = rememberArtColor(t.bigArt).forBackdrop()
    val drag = remember { Animatable(0f) }
    val scope = rememberCoroutineScope()
    var showLyrics by rememberSaveable { mutableStateOf(false) }
    // The "Up next" sheet: 0 closed .. 1 open. Follows the finger, springs when let go.
    var sheet by remember { mutableFloatStateOf(0f) }
    var settleJob by remember { mutableStateOf<Job?>(null) }
    val settle: (Float) -> Unit = { to ->
        settleJob?.cancel()
        settleJob = scope.launch {
            animate(sheet, to, animationSpec = spring(dampingRatio = 0.86f, stiffness = Spring.StiffnessMediumLow)) { v, _ -> sheet = v }
        }
    }
    // The cover sits back a little while paused and springs forward when music plays.
    val artScale by animateFloatAsState(
        if (p.isPlaying || p.buffering) 1f else 0.86f,
        spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessLow),
        label = "artScale"
    )

    BackHandler(onBack = onClose)
    BackHandler(enabled = sheet > 0f) { settle(0f) }

    BoxWithConstraints(Modifier.fillMaxSize().background(Bg)) {
        val sheetH = constraints.maxHeight * 0.9f
        val sheetHdp = maxHeight * 0.9f
        // Swipe down: the player follows your finger, shrinks a touch and rounds its corners.
        // Swipe up: the Up next sheet rises.
        val pull = (drag.value / 900f).coerceIn(0f, 1f)
        Box(
            Modifier.fillMaxSize()
                .graphicsLayer {
                    translationY = drag.value
                    val sc = 1f - 0.08f * pull - 0.05f * sheet
                    scaleX = sc; scaleY = sc
                    shape = RoundedCornerShape((32 * maxOf(pull, sheet)).dp)
                    clip = pull > 0f || sheet > 0f
                    alpha = 1f - 0.25f * pull
                }
                .background(Bg)
                .pointerInput(Unit) {
                    detectVerticalDragGestures(
                        onDragStart = { settleJob?.cancel() },
                        onDragEnd = {
                            when {
                                sheet > 0f -> settle(if (sheet > 0.18f) 1f else 0f)
                                drag.value > 260f -> scope.launch {
                                    drag.animateTo(drag.value + 400f, tween(140))
                                    onClose()
                                    drag.snapTo(0f)
                                }
                                else -> scope.launch { drag.animateTo(0f, spring(dampingRatio = 0.7f, stiffness = Spring.StiffnessMediumLow)) }
                            }
                        },
                        onDragCancel = {
                            if (sheet > 0f) settle(0f)
                            scope.launch { drag.animateTo(0f, spring()) }
                        },
                    ) { _, dy ->
                        if (sheet > 0f || (drag.value == 0f && dy < 0f)) {
                            sheet = (sheet - dy / sheetH).coerceIn(0f, 1f)
                        } else {
                            scope.launch { drag.snapTo((drag.value + dy).coerceAtLeast(0f)) }
                        }
                    }
                }
                .testTag("nowPlaying")
        ) {
            // Glass: the cover, blurred and tinted, behind everything (like desktop glass.py)
            if (settings.glass && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                Art(t.bigArt, Modifier.fillMaxSize().blur(70.dp), corner = 0.dp)
                // keeps a bright cover from washing out the text
                Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.28f)))
            }
            Box(
                Modifier.fillMaxSize().background(
                    Brush.verticalGradient(
                        listOf(tint.copy(alpha = 0.55f), Bg.copy(alpha = 0.82f), Bg),
                    )
                )
            )
            // A soft scrim under the controls so they read on any cover.
            Box(
                Modifier.fillMaxSize().background(
                    Brush.verticalGradient(0.45f to Color.Transparent, 1f to Color.Black.copy(alpha = 0.38f))
                )
            )

            Column(
                Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onClose, modifier = Modifier.offset(x = (-12).dp)) {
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
                        targetState = showLyrics,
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
                                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                                    Art(
                                        shown.bigArt,
                                        Modifier.fillMaxWidth().aspectRatio(1f)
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
                                            .graphicsLayer { translationX = swipe * 0.5f; rotationZ = swipe / 90f }
                                            .graphicsLayer { scaleX = artScale; scaleY = artScale }
                                            .shadow(28.dp, RoundedCornerShape(18.dp), ambientColor = tint, spotColor = tint),
                                        corner = 18.dp
                                    )
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))

                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    AnimatedContent(
                        targetState = t,
                        contentKey = { it.id },
                        transitionSpec = {
                            (fadeIn(tween(260, delayMillis = 80)) + slideInVertically(tween(300)) { h -> h / 3 }) togetherWith
                                fadeOut(tween(150)) using SizeTransform(clip = false)
                        },
                        modifier = Modifier.weight(1f),
                        label = "titles",
                    ) { shown ->
                        Column {
                            Text(shown.title, style = MaterialTheme.typography.headlineSmall, maxLines = 1, color = Fg,
                                modifier = Modifier.basicMarquee())
                            Text(shown.artist, style = MaterialTheme.typography.titleMedium, color = OnGlass, maxLines = 1,
                                overflow = TextOverflow.Ellipsis)
                        }
                    }
                    val liked = likedSongs.any { it.id == t.id }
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
                        val state = when { p.buffering -> 2; p.isPlaying -> 1; else -> 0 }
                        AnimatedContent(
                            targetState = state,
                            transitionSpec = {
                                (scaleIn(initialScale = 0.5f, animationSpec = spring(dampingRatio = 0.6f)) + fadeIn(tween(150))) togetherWith
                                    (scaleOut(targetScale = 0.5f) + fadeOut(tween(120)))
                            },
                            label = "playIcon",
                        ) { st ->
                            // Black on fire-orange: 7:1 contrast.
                            when (st) {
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
                    IconButton(onClick = { showLyrics = !showLyrics }, modifier = Modifier.testTag("lyricsToggle")) {
                        Icon(Icons.Rounded.Lyrics, if (showLyrics) "Hide lyrics" else "Lyrics",
                            tint = if (showLyrics) Accent else OnGlass, modifier = Modifier.popOnChange(showLyrics, 1.2f))
                    }
                    IconButton(onClick = { settle(1f) }) { Icon(QueueIcon, "Queue", tint = OnGlass) }
                }
                // Up next handle: tap, or drag up anywhere on the player
                val nextUp = p.queue.getOrNull(p.index + 1)
                Column(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .clickable { settle(1f) }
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

        // Dim the player as the sheet rises; tap the dim part to close.
        if (sheet > 0f) {
            Box(
                Modifier.fillMaxSize()
                    .background(Color.Black.copy(alpha = 0.55f * sheet))
                    .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { settle(0f) }
            )
            QueueSheet(
                p = p,
                progress = sheet,
                sheetHeightPx = sheetH,
                tint = tint,
                onProgress = { settleJob?.cancel(); sheet = it },
                onSettle = settle,
                onJump = vm::jumpTo,
                onMove = vm::move,
                onRemove = vm::removeAt,
                onClearUpcoming = vm::clearUpcoming,
                modifier = Modifier.align(Alignment.BottomCenter).height(sheetHdp)
                    .graphicsLayer { translationY = (1f - sheet) * sheetH },
            )
        }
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

@UnstableApi
@Composable
fun MiniPlayer(vm: EmberViewModel, onOpen: () -> Unit, modifier: Modifier = Modifier) {
    val p by vm.player.collectAsStateWithLifecycle()
    val t = p.current ?: return
    val tint = rememberArtColor(t.smallArt)
    val dur = p.durationMs.takeIf { it > 0 } ?: (parseDuration(t.duration) * 1000)
    val scope = rememberCoroutineScope()
    val dy = remember { Animatable(0f) }
    val dx = remember { Animatable(0f) }
    val back = spring<Float>(dampingRatio = 0.6f, stiffness = Spring.StiffnessMedium)
    Box(
        modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp)
            .graphicsLayer {
                translationY = dy.value
                translationX = dx.value
                val lift = (-dy.value / 300f).coerceIn(0f, 1f)
                scaleX = 1f + 0.04f * lift; scaleY = 1f + 0.04f * lift
                alpha = 1f - (kotlin.math.abs(dx.value) / 900f).coerceIn(0f, 0.5f)
            }
            // Swipe up to open the player
            .pointerInput(Unit) {
                detectVerticalDragGestures(
                    onDragEnd = {
                        val open = dy.value < -90f
                        if (open) onOpen()
                        scope.launch { dy.animateTo(0f, back) }
                    },
                    onDragCancel = { scope.launch { dy.animateTo(0f, back) } },
                ) { _, d -> scope.launch { dy.snapTo((dy.value + d).coerceIn(-300f, 24f)) } }
            }
            // Swipe sideways to skip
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
            .background(Brush.horizontalGradient(listOf(tint.copy(alpha = 0.35f), Color(0xFF242424))))
            .background(Color(0xFF1E1E1E).copy(alpha = 0.55f))
            .clickable(onClick = onOpen)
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
                    Art(shown.smallArt, Modifier.size(44.dp), corner = 8.dp)
                    Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                        Text(shown.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text(shown.artist, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 1, overflow = TextOverflow.Ellipsis)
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
                        if (playing) "Pause" else "Play", modifier = Modifier.size(30.dp))
                }
            }
            var skips by remember { mutableIntStateOf(0) }
            IconButton(onClick = { skips++; vm.next() }) { Icon(Icons.Rounded.SkipNext, "Next", modifier = Modifier.popOnChange(skips, 1.25f)) }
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
