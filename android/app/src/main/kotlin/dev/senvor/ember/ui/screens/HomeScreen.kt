package dev.senvor.ember.ui.screens

import androidx.compose.ui.text.font.FontWeight
import dev.senvor.ember.ui.theme.LineSoft
import dev.senvor.ember.ui.theme.Fg
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.SuggestionChipDefaults
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextAlign
import dev.senvor.ember.data.TopArtist
import dev.senvor.ember.ui.EmptyNote
import dev.senvor.ember.ui.OpenArtist
import dev.senvor.ember.ui.ArtistShelf
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.Panel
import java.util.Calendar

private val moods = listOf("Chill", "Lofi", "Sad", "Workout", "Party", "Focus", "Bollywood", "Punjabi")

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun HomeScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    onSettings: () -> Unit,
    onUpdate: (Updater.Update) -> Unit,
    share: (Track) -> Unit,
    onOpenSearch: () -> Unit = {},
) {
    val home by vm.home.collectAsStateWithLifecycle()
    val player by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val update by vm.update.collectAsStateWithLifecycle()
    val playingId = player.current?.id

    // Pull down to reload every shelf, the same as the refresh icon.
    var pulled by remember { mutableStateOf(false) }
    LaunchedEffect(home.busy) { if (!home.busy) pulled = false }
    PullToRefreshBox(
        isRefreshing = pulled && home.busy,
        onRefresh = { pulled = true; vm.loadHome(force = true) },
        modifier = Modifier.fillMaxSize(),
    ) {
    LazyColumn(Modifier.fillMaxSize().testTag("homeList"), contentPadding = contentPadding) {
        item {
            Row(
                Modifier.fillMaxWidth().statusBarsPadding().padding(start = 16.dp, end = 8.dp, top = 12.dp),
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
                    val busy = home.busy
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
        item(key = "moods") {
            MoodChips(home.moodLoading) { mood -> vm.openMood(mood, onOpenSearch) }
        }
        item { DailyMixCard(home.daily, onPlay = { vm.playAll(home.daily.tracks) },
            onShuffle = { vm.playAll(home.daily.tracks, start = 0, shuffle = true) },
            onRetry = { vm.loadHome(force = true) }) }

        if (home.because.tracks.isNotEmpty() || (home.because.loading && home.becauseTitle.isNotBlank())) {
            item { SectionTitle("Because you played ${home.becauseTitle}", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.because.tracks) }, Modifier.testTag("playAll_because"), enabled = home.because.tracks.isNotEmpty()) }) }
            item { CoverRow(home.because, playingId, "b", "these songs") { i -> vm.playAll(home.because.tracks, i) } }
        }

        if (home.picks.tracks.isNotEmpty() || home.picks.loading) {
            item { SectionTitle(home.picksTitle, subtitle = home.picksSub.takeIf { it.isNotBlank() }, trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.picks.tracks) }, Modifier.testTag("playAll_picks"), enabled = home.picks.tracks.isNotEmpty()) }) }
            item { CoverRow(home.picks, playingId, "p", "these picks") { i -> vm.playAll(home.picks.tracks, i) } }
        }

        // Show the shimmer while it loads instead of popping in later.
        if (home.artists.artists.isNotEmpty() || home.artists.loading) {
            item { SectionTitle("Your top artists", subtitle = "From what you play most", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playTopArtists() }, Modifier.testTag("playAll_artists"), enabled = home.artists.artists.isNotEmpty()) }) }
            item { ArtistRow(home.artists) { a -> vm.openArtist(a) } }
        }

        item { SectionTitle("New Finds", subtitle = "Fresh artists for you", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.finds.tracks) }, Modifier.testTag("playAll_finds"), enabled = home.finds.tracks.isNotEmpty()) }) }
        item { CoverRow(home.finds, playingId, "f", "new finds") { i -> vm.playAll(home.finds.tracks, i) } }

        if (home.recent.tracks.isNotEmpty()) {
            item { SectionTitle("Recently played", subtitle = "Jump back in", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.recent.tracks) }, Modifier.testTag("playAll_recent")) }) }
            itemsIndexed(home.recent.tracks.take(10), key = { _, t -> "h" + t.id }) { i, t ->
                TrackRow(
                    t, onClick = { vm.playAll(home.recent.tracks, i) },
                    modifier = Modifier.enterRise(i, key = "h" + t.id),
                    playing = t.id == playingId, saved = t.id in saved,
                    actions = songActions(vm, t, t.id in saved, share)
                )
            }
        }

        if (home.trending.tracks.isNotEmpty() || home.trending.loading) {
            item { SectionTitle("Trending in India", subtitle = "What everyone is playing", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.trending.tracks) }, Modifier.testTag("playAll_trending"), enabled = home.trending.tracks.isNotEmpty()) }) }
            item { CoverRow(home.trending, playingId, "t", "what's trending") { i -> vm.playAll(home.trending.tracks, i) } }
        }

        if (home.repeat.tracks.isNotEmpty()) {
            item { SectionTitle("On repeat", trailing = { dev.senvor.ember.ui.ShelfPlayAll({ vm.playAll(home.repeat.tracks) }, Modifier.testTag("playAll_repeat")) }) }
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
    home.artist?.let { a ->
        ArtistSheet(vm, a, playingId, saved, share)
    }
}

/** Pill chips for a quick mood: each opens the top playlist for "<mood> songs". */
@Composable
private fun MoodChips(loading: String?, onPick: (String) -> Unit) {
    LazyRow(
        contentPadding = PaddingValues(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.padding(top = 10.dp)
    ) {
        itemsIndexed(moods, key = { _, m -> "m$m" }) { i, m ->
            val press = remember { MutableInteractionSource() }
            SuggestionChip(
                onClick = { onPick(m) },
                label = { Text(m) },
                icon = if (loading == m) { {
                    CircularProgressIndicator(Modifier.size(14.dp), color = Accent, strokeWidth = 2.dp)
                } } else null,
                enabled = loading == null || loading == m,
                colors = SuggestionChipDefaults.suggestionChipColors(
                    containerColor = if (loading == m) Color.White else Card,
                    labelColor = if (loading == m) Color.Black else Fg,
                    disabledContainerColor = Card, disabledLabelColor = Dim),
                border = BorderStroke(1.dp, LineSoft),
                shape = RoundedCornerShape(20.dp),
                interactionSource = press,
                modifier = Modifier.enterRise(i, 12, key = "m$m").pressScale(press).testTag("mood_$m")
            )
        }
    }
}

/** Your top artists as round avatars with their names underneath. */
@Composable
private fun ArtistRow(shelf: ArtistShelf, onOpen: (TopArtist) -> Unit) {
    if (shelf.artists.isEmpty() && shelf.loading) {
        LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) { items(5) { Skeleton(Modifier.size(84.dp).clip(CircleShape)) } }
        return
    }
    LazyRow(
        contentPadding = PaddingValues(horizontal = 16.dp),
        horizontalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        itemsIndexed(shelf.artists, key = { _, a -> "a" + a.id }) { i, a ->
            val press = remember { MutableInteractionSource() }
            Column(
                Modifier.width(88.dp).enterRise(if (i < 4) i else 0, 16, key = "a" + a.id).pressScale(press)
                    .clip(RoundedCornerShape(10.dp))
                    .clickable(interactionSource = press, indication = ripple()) { onOpen(a) }
                    .testTag("artist"),
                horizontalAlignment = Alignment.CenterHorizontally
            ) {
                Art(a.art, Modifier.size(84.dp), corner = 42.dp)
                Spacer(Modifier.height(8.dp))
                Text(a.name, style = MaterialTheme.typography.titleSmall, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, textAlign = TextAlign.Center)
            }
        }
    }
}

/** An artist's top songs, in a sheet styled like Settings, with Play and Shuffle. */
@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
private fun ArtistSheet(
    vm: EmberViewModel,
    open: OpenArtist,
    playingId: String?,
    saved: Map<String, Any>,
    share: (Track) -> Unit,
) {
    ModalBottomSheet(onDismissRequest = vm::closeArtist, containerColor = Panel) {
        LazyColumn(Modifier.navigationBarsPadding().padding(bottom = 16.dp).testTag("artistSheet")) {
            item {
              Box(Modifier.fillMaxWidth()) {
                dev.senvor.ember.ui.ArtHeaderGradient(open.artist.art, Modifier.matchParentSize(), height = null)
                Row(Modifier.padding(start = 24.dp, end = 16.dp, top = 8.dp, bottom = 12.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Art(open.artist.art, Modifier.size(64.dp), corner = 32.dp)
                    Spacer(Modifier.width(16.dp))
                    Column(Modifier.weight(1f)) {
                        Text(open.artist.name, style = MaterialTheme.typography.titleLarge,
                            maxLines = 2, overflow = TextOverflow.Ellipsis)
                        Text(if (open.tracks.isNotEmpty()) "Top songs · ${open.tracks.size}" else "Top songs",
                            style = MaterialTheme.typography.bodySmall, color = Dim)
                    }
                }
              }
            }
            item {
                Column(Modifier.padding(horizontal = 24.dp)) {
                    dev.senvor.ember.ui.ActionRow(Modifier.padding(top = 6.dp, bottom = 8.dp)) {
                        dev.senvor.ember.ui.PlayAction(
                            onClick = { vm.playAll(open.tracks) }, enabled = open.tracks.isNotEmpty(),
                            modifier = Modifier.testTag("artist_play"),
                        )
                        var mixed by remember { mutableIntStateOf(0) }
                        dev.senvor.ember.ui.RoundAction(
                            onClick = { mixed++; vm.playAll(open.tracks, start = open.tracks.indices.random(), shuffle = true) },
                            description = "Shuffle", enabled = open.tracks.isNotEmpty(),
                            icon = Icons.Rounded.Shuffle, iconModifier = Modifier.wiggleOnChange(mixed),
                        )
                    }
                    if (open.loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = Accent, trackColor = Card)
                }
            }
            open.error?.let { e -> item { EmptyNote(Icons.Rounded.CloudOff, "Can't play this one", e) } }
            itemsIndexed(open.tracks, key = { i, t -> "as$i" + t.id }) { i, t ->
                TrackRow(
                    t, onClick = { vm.playAll(open.tracks, i) },
                    modifier = Modifier.enterRise(i).testTag("artist_track"),
                    playing = t.id == playingId, saved = t.id in saved,
                    actions = songActions(vm, t, t.id in saved, share)
                )
            }
        }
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
            dev.senvor.ember.ui.ActionRow(Modifier.testTag("mixActions")) {
                if (shelf.failed && shelf.tracks.isEmpty()) {
                    dev.senvor.ember.ui.RoundAction(onClick = onRetry, description = "Try again",
                        icon = Icons.Rounded.Refresh, iconModifier = Modifier.spinWhile(shelf.loading))
                } else {
                    dev.senvor.ember.ui.PlayAction(onClick = onPlay, enabled = shelf.tracks.isNotEmpty(),
                        modifier = Modifier.testTag("mixPlay"), iconModifier = Modifier.popOnChange(shelf.tracks.firstOrNull()?.id))
                    var mixed by remember { mutableIntStateOf(0) }
                    dev.senvor.ember.ui.RoundAction(onClick = { mixed++; onShuffle() }, description = "Shuffle",
                        enabled = shelf.tracks.isNotEmpty(), icon = Icons.Rounded.Shuffle,
                        iconModifier = Modifier.wiggleOnChange(mixed), modifier = Modifier.testTag("mixShuffle"))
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
private fun CoverRow(shelf: Shelf, playingId: String?, prefix: String = "f", what: String = "these songs", onPlay: (Int) -> Unit) {
    when {
        shelf.tracks.isEmpty() && shelf.loading -> LazyRow(
            contentPadding = PaddingValues(horizontal = 16.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) { items(4) { Skeleton(Modifier.size(140.dp)) } }
        shelf.tracks.isEmpty() -> Row(
            Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(if (shelf.failed) Icons.Rounded.CloudOff else Icons.Rounded.AutoAwesome, null, tint = Dim)
            Spacer(Modifier.width(10.dp))
            Text(if (shelf.failed) "Couldn't load $what. Pull down or tap refresh to try again." else "Play a few songs and new artists show up here.",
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
                Column(Modifier.width(140.dp).enterRise(if (i < 4) i else 0, 16, key = prefix + t.id).pressScale(press).clip(RoundedCornerShape(8.dp))
                    .clickable(interactionSource = press, indication = ripple()) { onPlay(i) }) {
                    Box {
                        Art(t.bigArt, Modifier.fillMaxWidth().aspectRatio(1f), corner = 8.dp)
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
                    Text(t.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                        color = Fg, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    Text(t.artist, style = MaterialTheme.typography.bodySmall, color = Dim, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
            }
        }
        }
    }
}
