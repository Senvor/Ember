package dev.senvor.ember.ui.screens

import dev.senvor.ember.ui.spinWhile
import dev.senvor.ember.ui.turnOnChange
import dev.senvor.ember.ui.wiggleOnChange
import dev.senvor.ember.ui.popOnChange
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AutoAwesome
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.R
import dev.senvor.ember.data.Track
import dev.senvor.ember.data.Updater
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.SectionTitle
import dev.senvor.ember.ui.Shelf
import dev.senvor.ember.ui.Skeleton
import dev.senvor.ember.ui.enterRise
import dev.senvor.ember.ui.pressScale
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.material3.ripple
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import dev.senvor.ember.ui.TrackRow
import dev.senvor.ember.ui.songActions
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Gold
import java.util.Calendar

@UnstableApi
@Composable
fun HomeScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    onSettings: () -> Unit,
    onUpdate: (Updater.Update) -> Unit,
    share: (Track) -> Unit,
) {
    val home by vm.home.collectAsStateWithLifecycle()
    val player by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val update by vm.update.collectAsStateWithLifecycle()
    val playingId = player.current?.id

    LazyColumn(Modifier.fillMaxSize(), contentPadding = contentPadding) {
        item {
            Row(
                Modifier.fillMaxWidth().statusBarsPadding().padding(start = 20.dp, end = 8.dp, top = 12.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(painterResource(R.drawable.ic_notification), null, tint = Accent,
                    modifier = Modifier.size(26.dp))
                Spacer(Modifier.width(10.dp))
                val narrow = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp < 380
                val tiny = androidx.compose.ui.platform.LocalConfiguration.current.screenWidthDp < 340
                Text(greeting(),
                    style = if (tiny) MaterialTheme.typography.titleLarge else if (narrow) MaterialTheme.typography.headlineSmall else MaterialTheme.typography.headlineMedium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                IconButton(onClick = { vm.loadHome(force = true) }) {
                    val busy = home.daily.loading || home.finds.loading || home.picks.loading || home.repeat.loading
                    Icon(Icons.Rounded.Refresh, "Refresh", tint = if (busy) Accent else Dim, modifier = Modifier.spinWhile(busy))
                }
                var gear by remember { mutableIntStateOf(0) }
                IconButton(onClick = { gear++; onSettings() }) {
                    Icon(Icons.Rounded.Settings, "Settings", tint = Dim, modifier = Modifier.turnOnChange(gear, 120f))
                }
            }
        }
        update?.let { u ->
            item {
                val step by vm.updateStep.collectAsStateWithLifecycle()
                UpdateBanner(u, step) { vm.installUpdate() }
            }
        }
        item { DailyMixCard(home.daily, onPlay = { vm.playAll(home.daily.tracks) },
            onShuffle = { vm.playAll(home.daily.tracks, start = 0, shuffle = true) },
            onRetry = { vm.loadHome(force = true) }) }

        if (home.picks.tracks.isNotEmpty() || home.picks.loading) {
            item { SectionTitle(home.picksTitle) }
            if (home.picksSub.isNotBlank()) item {
                Text(home.picksSub, style = MaterialTheme.typography.bodySmall, color = Dim,
                    modifier = Modifier.padding(start = 20.dp, bottom = 8.dp).offset(y = (-6).dp))
            }
            item { CoverRow(home.picks, playingId, "p") { i -> vm.playAll(home.picks.tracks, i) } }
        }

        item { SectionTitle("New Finds") }
        item { CoverRow(home.finds, playingId) { i -> vm.playAll(home.finds.tracks, i) } }

        if (home.repeat.tracks.isNotEmpty()) {
            item { SectionTitle("On repeat") }
            itemsIndexed(home.repeat.tracks.take(8), key = { _, t -> "r" + t.id }) { i, t ->
                TrackRow(
                    t, onClick = { vm.playAll(home.repeat.tracks, i) },
                    modifier = Modifier.enterRise(i, key = "r" + t.id),
                    playing = t.id == playingId, saved = t.id in saved,
                    actions = songActions(vm, t, t.id in saved, share)
                )
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}

private fun greeting(): String = when (Calendar.getInstance().get(Calendar.HOUR_OF_DAY)) {
    in 5..11 -> "Good morning"
    in 12..16 -> "Good afternoon"
    in 17..21 -> "Good evening"
    else -> "Late night"
}

@Composable
private fun UpdateBanner(u: Updater.Update, step: EmberViewModel.UpdateStep, onClick: () -> Unit) {
    Surface(
        color = Accent.copy(alpha = 0.12f), shape = RoundedCornerShape(14.dp),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp)
    ) {
        Row(Modifier.padding(start = 14.dp, end = 6.dp, top = 4.dp, bottom = 4.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.SystemUpdate, null, tint = Accent)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text("Ember ${u.tag} is out", style = MaterialTheme.typography.titleSmall)
                when (step) {
                    is EmberViewModel.UpdateStep.Downloading -> {
                        Text("Downloading ${(step.progress * 100).toInt()}%", style = MaterialTheme.typography.bodySmall, color = Dim)
                        androidx.compose.material3.LinearProgressIndicator(
                            progress = { step.progress }, color = Accent,
                            modifier = Modifier.fillMaxWidth().padding(top = 4.dp, end = 8.dp))
                    }
                    is EmberViewModel.UpdateStep.Failed ->
                        Text(step.why, style = MaterialTheme.typography.bodySmall, color = Dim)
                    else -> Text("Tap Update to install it.", style = MaterialTheme.typography.bodySmall, color = Dim)
                }
            }
            TextButton(onClick = onClick, enabled = step !is EmberViewModel.UpdateStep.Downloading) { Text("Update") }
        }
    }
}

@Composable
private fun DailyMixCard(shelf: Shelf, onPlay: () -> Unit, onShuffle: () -> Unit, onRetry: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)
            .clip(RoundedCornerShape(22.dp))
            .background(Brush.linearGradient(listOf(Color(0xFF3A1606), Color(0xFF1E120C), Color(0xFF161616))))
    ) {
        Column(Modifier.padding(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Collage(shelf)
                Spacer(Modifier.width(16.dp))
                Column(Modifier.weight(1f)) {
                    Text("DAILY MIX", style = MaterialTheme.typography.labelMedium, color = Gold)
                    Spacer(Modifier.height(4.dp))
                    Text("Made for today", style = MaterialTheme.typography.headlineSmall)
                    Spacer(Modifier.height(4.dp))
                    val sub = when {
                        shelf.loading && shelf.tracks.isEmpty() -> "Mixing your songs…"
                        shelf.tracks.isNotEmpty() -> shelf.tracks.map { it.artist.substringBefore(",").trim() }.distinct().take(3).joinToString(", ")
                        else -> "Couldn't load your mix"
                    }
                    Text(sub, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 2,
                        overflow = TextOverflow.Ellipsis)
                }
            }
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                if (shelf.failed && shelf.tracks.isEmpty()) {
                    FilledTonalButton(onClick = onRetry) {
                        Icon(Icons.Rounded.Refresh, null, Modifier.size(18.dp).spinWhile(shelf.loading)); Spacer(Modifier.width(6.dp)); Text("Try again")
                    }
                } else {
                    Button(onClick = onPlay, enabled = shelf.tracks.isNotEmpty(),
                        colors = ButtonDefaults.buttonColors(containerColor = Accent, contentColor = Color.Black)) {
                        Icon(Icons.Rounded.PlayArrow, null, Modifier.size(20.dp).popOnChange(shelf.tracks.firstOrNull()?.id)); Spacer(Modifier.width(4.dp)); Text("Play")
                    }
                    var mixed by remember { mutableIntStateOf(0) }
                    FilledTonalButton(onClick = { mixed++; onShuffle() }, enabled = shelf.tracks.isNotEmpty()) {
                        Icon(Icons.Rounded.Shuffle, null, Modifier.size(18.dp).wiggleOnChange(mixed)); Spacer(Modifier.width(6.dp)); Text("Shuffle")
                    }
                }
            }
        }
    }
}

@Composable
private fun Collage(shelf: Shelf) {
    val urls = shelf.tracks.take(4).map { it.smallArt }
    Box(Modifier.size(104.dp).clip(RoundedCornerShape(14.dp))) {
        if (urls.size < 4) {
            if (urls.isNotEmpty()) Art(urls[0], Modifier.fillMaxSize(), corner = 0.dp)
            else Skeleton(Modifier.fillMaxSize())
        } else {
            Column {
                Row { Art(urls[0], Modifier.size(52.dp), 0.dp); Art(urls[1], Modifier.size(52.dp), 0.dp) }
                Row { Art(urls[2], Modifier.size(52.dp), 0.dp); Art(urls[3], Modifier.size(52.dp), 0.dp) }
            }
        }
    }
}

@Composable
private fun CoverRow(shelf: Shelf, playingId: String?, prefix: String = "f", onPlay: (Int) -> Unit) {
    when {
        shelf.tracks.isEmpty() && shelf.loading -> LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) { items(4) { Skeleton(Modifier.size(140.dp)) } }
        shelf.tracks.isEmpty() -> Row(
            Modifier.padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(if (shelf.failed) Icons.Rounded.CloudOff else Icons.Rounded.AutoAwesome, null, tint = Dim)
            Spacer(Modifier.width(10.dp))
            Text(if (shelf.failed) "Couldn't load ${if (prefix == "f") "new finds" else "these picks"}. Tap refresh up top." else "Play a few songs and new artists show up here.",
                style = MaterialTheme.typography.bodyMedium, color = Dim)
        }
        else -> {
        // Warm the cover cache for the whole shelf so a fast fling finds art ready.
        val ctx = androidx.compose.ui.platform.LocalContext.current
        LaunchedEffect(shelf.tracks) {
            shelf.tracks.forEach { t ->
                coil.Coil.imageLoader(ctx).enqueue(coil.request.ImageRequest.Builder(ctx).data(t.bigArt).build())
            }
        }
        LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            itemsIndexed(shelf.tracks, key = { _, t -> prefix + t.id }) { i, t ->
                val press = remember { MutableInteractionSource() }
                Column(Modifier.width(140.dp).enterRise(if (i < 4) i else 0, 16, key = prefix + t.id).pressScale(press).clip(RoundedCornerShape(10.dp))
                    .clickable(interactionSource = press, indication = ripple()) { onPlay(i) }) {
                    Box {
                        Art(t.bigArt, Modifier.fillMaxWidth().aspectRatio(1f), corner = 10.dp)
                        Box(
                            Modifier.align(Alignment.BottomEnd).padding(8.dp).size(34.dp)
                                .clip(CircleShape).background(if (t.id == playingId) Accent else Color.Black.copy(alpha = 0.6f)),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(Icons.Rounded.PlayArrow, null,
                                tint = if (t.id == playingId) Color.Black else Color.White, modifier = Modifier.size(20.dp))
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    Text(t.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(t.artist, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
        }
    }
}
