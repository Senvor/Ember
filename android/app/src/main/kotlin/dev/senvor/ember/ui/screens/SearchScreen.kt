package dev.senvor.ember.ui.screens

import dev.senvor.ember.ui.theme.LineSoft
import dev.senvor.ember.ui.theme.Fg
import androidx.compose.foundation.BorderStroke
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.QueueMusic
import androidx.compose.material.icons.rounded.LibraryAdd
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.OutlinedButton
import dev.senvor.ember.data.OnlinePlaylist
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.SearchMode
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.material.icons.rounded.Download
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.rounded.NorthWest
import androidx.compose.ui.Alignment
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.SearchOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.SuggestionChipDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableIntStateOf
import dev.senvor.ember.ui.wiggleOnChange
import dev.senvor.ember.ui.popOnChange
import androidx.compose.ui.Modifier
import dev.senvor.ember.ui.enterRise
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.runtime.remember
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.EmptyNote
import dev.senvor.ember.ui.SectionTitle
import dev.senvor.ember.ui.TrackRow
import dev.senvor.ember.ui.songActions
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.Dim

private val ideas = listOf(
    "Arijit Singh", "Lo-fi beats", "Lil Peep", "Bollywood hits", "Phonk",
    "Anuv Jain", "The Weeknd", "Punjabi", "Chill indie", "AP Dhillon"
)

@OptIn(ExperimentalLayoutApi::class)
@UnstableApi
@Composable
fun SearchScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    focus: FocusRequester,
    share: (Track) -> Unit,
    /** False while the player is open on top, so Back goes to the player first. */
    backEnabled: Boolean = true,
) {
    val s by vm.search.collectAsStateWithLifecycle()
    val player by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val downloading by vm.downloading.collectAsStateWithLifecycle()
    val likedSongs by vm.liked.collectAsStateWithLifecycle()
    val likedIds = remember(likedSongs) { likedSongs.map { it.id }.toSet() }
    val fm = LocalFocusManager.current
    val open = s.open
    BackHandler(enabled = open != null && backEnabled) { vm.closePlaylist() }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = contentPadding) {
        item {
            Text("Search", style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.statusBarsPadding().padding(start = 16.dp, top = 16.dp, bottom = 12.dp))
        }
        item {
            TextField(
                value = s.query,
                onValueChange = vm::setQuery,
                placeholder = { Text(if (s.mode == SearchMode.Playlists) "Playlists, moods, artists" else "Songs, artists, moods") },
                leadingIcon = { Icon(Icons.Rounded.Search, null, tint = Dim) },
                trailingIcon = {
                    if (s.query.isNotEmpty()) IconButton(onClick = { vm.setQuery("") }) {
                        Icon(Icons.Rounded.Close, "Clear", tint = Dim)
                    }
                },
                singleLine = true,
                shape = RoundedCornerShape(16.dp),
                colors = TextFieldDefaults.colors(
                    focusedContainerColor = Card, unfocusedContainerColor = Card,
                    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                    cursorColor = Accent,
                ),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                keyboardActions = KeyboardActions(onSearch = { vm.runSearch(); fm.clearFocus() }),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp)
                    .focusRequester(focus).testTag("search")
            )
        }
        item {
            Row(Modifier.padding(start = 16.dp, top = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(SearchMode.Songs to "Songs", SearchMode.Playlists to "Playlists").forEach { (m, label) ->
                    FilterChip(
                        selected = s.mode == m,
                        onClick = { vm.setSearchMode(m) },
                        label = { Text(label) },
                        shape = RoundedCornerShape(20.dp),
                        border = null,
                        colors = FilterChipDefaults.filterChipColors(
                            containerColor = Card, labelColor = Fg, selectedContainerColor = Color.White,
                            selectedLabelColor = Color.Black,
                        ),
                        modifier = Modifier.testTag("mode_$label"),
                    )
                }
            }
        }
        item {
            Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
                if (s.loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = Accent, trackColor = Card)
            }
        }
        if (s.suggestions.isNotEmpty() && open == null) {
            itemsIndexed(s.suggestions, key = { _, q -> "q$q" }) { i, q ->
                SuggestionRow(
                    q, typed = s.query,
                    onPick = { vm.runSearch(q); fm.clearFocus() },
                    onFill = { vm.setQuery("$q ") },
                    modifier = Modifier.animateItem().enterRise(i, 10).testTag("suggestion"),
                )
            }
            item { Spacer(Modifier.height(8.dp)) }
        }
        val empty = if (s.mode == SearchMode.Playlists) s.playlists.isEmpty() else s.results.isEmpty()
        when {
            open != null -> {
                item(key = "plhead") {
                  Box(Modifier.fillMaxWidth()) {
                    // The cover's colour fading into the page behind the header.
                    dev.senvor.ember.ui.ArtHeaderGradient(open.info.thumb, Modifier.matchParentSize(), height = null)
                    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            IconButton(onClick = vm::closePlaylist, modifier = Modifier.testTag("pl_back")) {
                                Icon(Icons.AutoMirrored.Rounded.ArrowBack, "Back to playlists")
                            }
                            Text("Playlists", color = Dim, style = MaterialTheme.typography.labelLarge)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
                            Art(open.info.thumb, Modifier.size(112.dp), corner = 8.dp)
                            Spacer(Modifier.width(16.dp))
                            Column(Modifier.weight(1f)) {
                                Text(open.title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                                    maxLines = 3, overflow = TextOverflow.Ellipsis)
                                Text(open.author + if (open.tracks.isNotEmpty()) " · ${open.tracks.size} songs" else "",
                                    color = Dim, style = MaterialTheme.typography.bodyMedium, maxLines = 2,
                                    overflow = TextOverflow.Ellipsis)
                            }
                        }
                        // Icon-only round actions; FlowRow still wraps them on a 320dp phone.
                        FlowRow(
                            Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 8.dp),
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            dev.senvor.ember.ui.PlayAction(
                                onClick = { vm.playAll(open.tracks) }, enabled = open.tracks.isNotEmpty(),
                                modifier = Modifier.testTag("pl_play"),
                            )
                            var mixed by remember { mutableIntStateOf(0) }
                            dev.senvor.ember.ui.RoundAction(
                                onClick = { mixed++; vm.playAll(open.tracks, start = open.tracks.indices.random(), shuffle = true) },
                                description = "Shuffle", enabled = open.tracks.isNotEmpty(),
                                icon = Icons.Rounded.Shuffle, iconModifier = Modifier.wiggleOnChange(mixed),
                            )
                            var kept by remember { mutableIntStateOf(0) }
                            dev.senvor.ember.ui.RoundAction(
                                onClick = { kept++; vm.keepPlaylist(open.title, open.tracks) },
                                description = "Save to Library", enabled = open.tracks.isNotEmpty(),
                                icon = Icons.Rounded.LibraryAdd, iconModifier = Modifier.popOnChange(kept),
                                modifier = Modifier.testTag("pl_save"),
                            )
                            // Saves it to Library and keeps every song on the phone.
                            dev.senvor.ember.ui.RoundAction(
                                onClick = { vm.keepAndDownload(open.title, open.tracks) },
                                description = "Download", enabled = open.tracks.isNotEmpty(),
                                icon = Icons.Rounded.Download, modifier = Modifier.testTag("pl_download"),
                            )
                        }
                        if (open.loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = Accent, trackColor = Card)
                    }
                  }
                }
                if (open.error != null) item { EmptyNote(Icons.Rounded.CloudOff, "Can't play this one", open.error) }
                itemsIndexed(open.tracks, key = { i, t -> "p$i" + t.id }) { i, t ->
                    TrackRow(
                        t, onClick = { vm.playAll(open.tracks, start = i); fm.clearFocus() },
                        playing = t.id == player.current?.id,
                        saved = t.id in saved,
                        liked = t.id in likedIds,
                        progress = downloading[t.id],
                        actions = songActions(vm, t, t.id in saved, share),
                        modifier = Modifier.animateItem().enterRise(i).testTag("pl_track")
                    )
                }
            }
            s.error != null -> item { EmptyNote(Icons.Rounded.CloudOff, "No connection", s.error!!) }
            empty && s.searched && !s.loading -> item {
                EmptyNote(Icons.Rounded.SearchOff, "Nothing found", "Try a different spelling or just the artist's name.")
            }
            empty -> {
                item { SectionTitle("Try") }
                item {
                    FlowRow(
                        Modifier.padding(horizontal = 16.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        ideas.forEach { idea ->
                            SuggestionChip(
                                onClick = { vm.runSearch(idea); fm.clearFocus() },
                                label = { Text(idea) },
                                colors = SuggestionChipDefaults.suggestionChipColors(containerColor = Card, labelColor = Fg),
                                border = BorderStroke(1.dp, LineSoft),
                                shape = RoundedCornerShape(20.dp)
                            )
                        }
                    }
                }
            }
            s.mode == SearchMode.Playlists -> itemsIndexed(s.playlists, key = { _, p -> "l" + p.id }) { i, p ->
                PlaylistRow(p, onClick = { vm.openPlaylist(p); fm.clearFocus() },
                    modifier = Modifier.animateItem().enterRise(i).testTag("playlist_result"))
            }
            else -> itemsIndexed(s.results, key = { _, t -> "s" + t.id }) { i, t ->
                TrackRow(
                    t, onClick = { vm.play(t); fm.clearFocus() },
                    playing = t.id == player.current?.id,
                    saved = t.id in saved,
                    liked = t.id in likedIds,
                    progress = downloading[t.id],
                    actions = songActions(vm, t, t.id in saved, share),
                    modifier = Modifier.animateItem().enterRise(i).testTag("result")
                )
            }
        }
    }
}


/** One suggestion: the part already typed stays dim, the rest is bold, like YouTube Music.
 *  The arrow puts the suggestion into the box so you can keep typing. */
@Composable
private fun SuggestionRow(
    text: String,
    typed: String,
    onPick: () -> Unit,
    onFill: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Row(
        modifier.fillMaxWidth().clickable(onClick = onPick).padding(start = 16.dp, end = 4.dp, top = 2.dp, bottom = 2.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(Icons.Rounded.Search, null, tint = Dim, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(16.dp))
        val t = typed.trim()
        val label = buildAnnotatedString {
            if (t.isNotEmpty() && text.startsWith(t, ignoreCase = true)) {
                withStyle(SpanStyle(color = Dim)) { append(text.substring(0, t.length)) }
                withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(text.substring(t.length)) }
            } else withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(text) }
        }
        Text(label, style = MaterialTheme.typography.bodyLarge, maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
        IconButton(onClick = onFill) {
            Icon(Icons.Rounded.NorthWest, "Fill in", tint = Dim, modifier = Modifier.size(20.dp))
        }
    }
}


/** A YouTube Music playlist in search results. */
@Composable
private fun PlaylistRow(p: OnlinePlaylist, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.fillMaxWidth().clickable(onClick = onClick).padding(horizontal = 16.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Art(p.thumb, Modifier.size(60.dp), corner = 10.dp)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(p.title, style = MaterialTheme.typography.bodyLarge, fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(p.subtitle, style = MaterialTheme.typography.bodySmall, color = Dim,
                maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Icon(Icons.AutoMirrored.Rounded.QueueMusic, null, tint = Dim, modifier = Modifier.size(22.dp))
    }
}
