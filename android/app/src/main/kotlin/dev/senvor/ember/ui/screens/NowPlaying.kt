package dev.senvor.ember.ui.screens

import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.basicMarquee
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
    onQueue: () -> Unit,
    share: (Track) -> Unit,
) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val downloading by vm.downloading.collectAsStateWithLifecycle()
    val sleep by vm.sleep.collectAsStateWithLifecycle()
    val settings by vm.settings.collectAsStateWithLifecycle()
    val t = p.current
    if (t == null) {
        androidx.compose.runtime.LaunchedEffect(Unit) { onClose() }
        return
    }
    val tint = rememberArtColor(t.bigArt)
    var drag by remember { mutableFloatStateOf(0f) }

    BackHandler(onBack = onClose)

    Box(
        Modifier.fillMaxSize()
            .offset { IntOffset(0, drag.coerceAtLeast(0f).roundToInt()) }
            .background(Bg)
            .pointerInput(Unit) {
                detectVerticalDragGestures(
                    onDragEnd = { if (drag > 260f) onClose() else drag = 0f },
                    onDragCancel = { drag = 0f },
                ) { _, dy -> drag += dy }
            }
            .testTag("nowPlaying")
    ) {
        // Glass: the cover, blurred and tinted, behind everything (like desktop glass.py)
        if (settings.glass && Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            Art(t.bigArt, Modifier.fillMaxSize().blur(70.dp), corner = 0.dp)
        }
        Box(
            Modifier.fillMaxSize().background(
                Brush.verticalGradient(
                    listOf(tint.copy(alpha = 0.55f), Bg.copy(alpha = 0.82f), Bg),
                )
            )
        )

        Column(
            Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                IconButton(onClick = onClose, modifier = Modifier.offset(x = (-12).dp)) {
                    Icon(Icons.Rounded.KeyboardArrowDown, "Close", modifier = Modifier.size(32.dp))
                }
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("PLAYING FROM QUEUE", style = MaterialTheme.typography.labelSmall, color = Dim, letterSpacing = 1.2.sp)
                    Text("${p.index + 1} of ${p.queue.size}", style = MaterialTheme.typography.labelMedium)
                }
                SleepButton(sleep, vm::setSleep, Modifier.offset(x = 12.dp))
            }

            Spacer(Modifier.weight(0.6f))
            AnimatedContent(t.id, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "art") { _ ->
                Art(
                    t.bigArt,
                    Modifier.fillMaxWidth().aspectRatio(1f)
                        .shadow(28.dp, RoundedCornerShape(18.dp), ambientColor = tint, spotColor = tint),
                    corner = 18.dp
                )
            }
            Spacer(Modifier.weight(0.5f))

            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(t.title, style = MaterialTheme.typography.headlineSmall, maxLines = 1,
                        modifier = Modifier.basicMarquee())
                    Text(t.artist, style = MaterialTheme.typography.titleMedium, color = Dim, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                }
                val prog = downloading[t.id]
                when {
                    prog != null -> CircularProgressIndicator(progress = { prog }, color = Accent,
                        strokeWidth = 2.5.dp, modifier = Modifier.padding(12.dp).size(24.dp))
                    t.id in saved -> IconButton(onClick = {}) { Icon(Icons.Rounded.DownloadDone, "Saved", tint = Accent) }
                    else -> IconButton(onClick = { vm.download(t) }) { Icon(Icons.Rounded.Download, "Download") }
                }
            }

            Spacer(Modifier.height(18.dp))
            Seekbar(p.positionMs, p.durationMs.takeIf { it > 0 } ?: (parseDuration(t.duration) * 1000), vm::seekTo)

            Row(
                Modifier.fillMaxWidth().padding(top = 8.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(onClick = vm::toggleShuffle) {
                    Icon(Icons.Rounded.Shuffle, "Shuffle", tint = if (p.shuffle) Accent else Dim)
                }
                IconButton(onClick = vm::previous, modifier = Modifier.size(56.dp)) {
                    Icon(Icons.Rounded.SkipPrevious, "Previous", modifier = Modifier.size(38.dp))
                }
                Box(
                    Modifier.size(76.dp).clip(CircleShape).background(Accent).clickable(onClick = vm::toggle)
                        .testTag("playPause"),
                    contentAlignment = Alignment.Center
                ) {
                    if (p.buffering) CircularProgressIndicator(color = Color.Black, strokeWidth = 3.dp, modifier = Modifier.size(34.dp))
                    else Icon(if (p.isPlaying) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                        if (p.isPlaying) "Pause" else "Play", tint = Color.Black, modifier = Modifier.size(42.dp))
                }
                IconButton(onClick = vm::next, modifier = Modifier.size(56.dp)) {
                    Icon(Icons.Rounded.SkipNext, "Next", modifier = Modifier.size(38.dp))
                }
                IconButton(onClick = vm::cycleRepeat) {
                    Icon(if (p.repeat == Player.REPEAT_MODE_ONE) Icons.Rounded.RepeatOne else Icons.Rounded.Repeat,
                        "Repeat", tint = if (p.repeat == Player.REPEAT_MODE_OFF) Dim else Accent)
                }
            }

            p.error?.let {
                Text(it, color = Accent, style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(top = 10.dp).clickable(onClick = vm::dismissError))
            }

            Spacer(Modifier.weight(0.4f))
            Row(Modifier.fillMaxWidth().padding(bottom = 12.dp), horizontalArrangement = Arrangement.SpaceBetween) {
                IconButton(onClick = { share(t) }) { Icon(Icons.Rounded.Share, "Share", tint = Dim) }
                IconButton(onClick = { vm.startRadio(t) }) { Icon(Icons.Rounded.Radio, "Start radio", tint = Dim) }
                IconButton(onClick = onQueue) { Icon(QueueIcon, "Queue", tint = Dim) }
            }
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
                inactiveTrackColor = Color.White.copy(alpha = 0.18f)
            ),
            modifier = Modifier.fillMaxWidth().height(28.dp)
        )
        Row(Modifier.fillMaxWidth()) {
            val shown = dragging?.let { (it * duration).toLong() } ?: position
            Text(formatTime(shown), fontFamily = Mono, fontSize = 12.sp, color = Dim)
            Spacer(Modifier.weight(1f))
            Text(if (duration > 0) formatTime(duration) else "--:--", fontFamily = Mono, fontSize = 12.sp, color = Dim)
        }
    }
}

@Composable
private fun SleepButton(sleep: Long, onSet: (Int) -> Unit, modifier: Modifier = Modifier) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        IconButton(onClick = { open = true }) {
            Icon(Icons.Rounded.Bedtime, "Sleep timer", tint = if (sleep != 0L) Accent else Dim)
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
    Box(
        modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(Brush.horizontalGradient(listOf(tint.copy(alpha = 0.35f), Color(0xFF242424))))
            .background(Color(0xFF1E1E1E).copy(alpha = 0.55f))
            .clickable(onClick = onOpen)
            .testTag("miniPlayer")
    ) {
        Row(Modifier.padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            Art(t.smallArt, Modifier.size(44.dp), corner = 8.dp)
            Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
                Text(t.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(t.artist, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            IconButton(onClick = vm::toggle) {
                if (p.buffering) CircularProgressIndicator(Modifier.size(22.dp), color = Accent, strokeWidth = 2.dp)
                else Icon(if (p.isPlaying) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                    if (p.isPlaying) "Pause" else "Play", modifier = Modifier.size(30.dp))
            }
            IconButton(onClick = vm::next) { Icon(Icons.Rounded.SkipNext, "Next") }
        }
        Box(
            Modifier.align(Alignment.BottomStart).padding(horizontal = 14.dp)
                .fillMaxWidth(if (dur > 0) (p.positionMs.toFloat() / dur).coerceIn(0f, 1f) else 0f)
                .height(2.dp).background(Accent)
        )
    }
}
