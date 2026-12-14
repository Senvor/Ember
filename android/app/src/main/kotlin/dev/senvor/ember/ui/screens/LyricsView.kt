package dev.senvor.ember.ui.screens

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Lyrics
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Fg
import dev.senvor.ember.ui.theme.OnGlass

/**
 * Karaoke-style lyrics in Now Playing: the line being sung is orange and
 * centred, the list scrolls itself along, and tapping a line jumps there.
 * Plain (unsynced) lyrics just scroll by hand.
 */
@UnstableApi
@Composable
fun LyricsView(vm: EmberViewModel, track: Track, positionMs: Long, modifier: Modifier = Modifier) {
    val state by vm.lyrics.collectAsStateWithLifecycle()
    LaunchedEffect(track.id) { vm.loadLyrics(track) }
    DisposableEffect(Unit) {
        vm.fastPoll = true
        onDispose { vm.fastPoll = false }
    }
    val lyr = state.lyrics.takeIf { state.id == track.id }
    Box(modifier.testTag("lyrics"), contentAlignment = Alignment.Center) {
        when {
            state.id != track.id || state.loading -> CircularProgressIndicator(color = Accent, strokeWidth = 2.5.dp)
            lyr == null || lyr.isEmpty -> Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Icon(Icons.Rounded.Lyrics, null, tint = OnGlass)
                Text(if (state.failed) "Couldn't load lyrics" else "No lyrics for this song",
                    color = OnGlass, style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.padding(top = 8.dp))
                TextButton(onClick = { vm.loadLyrics(track, force = true) }) { Text("Try again", color = Accent) }
            }
            else -> {
                val current = lyr.lineAt(positionMs + 250)
                val list = rememberLazyListState()
                BoxWithConstraints(Modifier.fillMaxSize()) {
                    val half = maxHeight * 0.38f
                    LaunchedEffect(current, lyr) {
                        if (lyr.synced && current >= 0) list.animateScrollToItem(current)
                    }
                    LazyColumn(
                        state = list,
                        contentPadding = PaddingValues(top = if (lyr.synced) half else 12.dp, bottom = maxHeight * 0.5f),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.fillMaxSize()
                            // soft fade at the top and bottom edges
                            .graphicsLayer { compositingStrategy = CompositingStrategy.Offscreen }
                            .drawWithContent {
                                drawContent()
                                drawRect(
                                    Brush.verticalGradient(
                                        0f to Color.Transparent, 0.12f to Color.Black,
                                        0.85f to Color.Black, 1f to Color.Transparent
                                    ),
                                    blendMode = BlendMode.DstIn
                                )
                            },
                    ) {
                        itemsIndexed(lyr.lines) { i, line ->
                            LyricLine(line.text.ifBlank { "♪" }, i == current, i < current, lyr.synced) {
                                vm.seekTo(line.ms)
                            }
                        }
                        item {
                            Text(
                                (if (lyr.synced) "Synced lyrics" else "Lyrics") +
                                    if (lyr.source.isNotBlank()) " · ${lyr.source}" else "",
                                color = OnGlass, style = MaterialTheme.typography.labelSmall,
                                modifier = Modifier.padding(top = 18.dp, start = 4.dp)
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun LyricLine(text: String, active: Boolean, past: Boolean, synced: Boolean, onTap: () -> Unit) {
    // Lines you haven't reached yet are a light grey; sung ones a touch dimmer;
    // the current line orange and a little bigger. All stay readable on the dark glass.
    val color by animateColorAsState(
        when {
            active -> Accent
            !synced -> Fg
            past -> OnGlass.copy(alpha = 0.78f)
            else -> Fg.copy(alpha = 0.9f)
        }, tween(250), label = "lyricColor"
    )
    val scale by animateFloatAsState(if (active) 1.06f else 1f,
        spring(dampingRatio = Spring.DampingRatioMediumBouncy, stiffness = Spring.StiffnessLow), label = "lyricScale")
    Text(
        text,
        color = color,
        fontSize = 22.sp,
        lineHeight = 29.sp,
        fontWeight = if (active) FontWeight.Bold else FontWeight.SemiBold,
        textAlign = TextAlign.Start,
        style = MaterialTheme.typography.titleLarge,
        modifier = Modifier.fillMaxWidth()
            .graphicsLayer { scaleX = scale; scaleY = scale; transformOrigin = androidx.compose.ui.graphics.TransformOrigin(0f, 0.5f) }
            .clip(RoundedCornerShape(10.dp))
            .clickable(enabled = synced, onClick = onTap)
            .padding(horizontal = 4.dp, vertical = 4.dp)
            .testTag(if (active) "lyricActive" else "lyricLine"),
    )
}
