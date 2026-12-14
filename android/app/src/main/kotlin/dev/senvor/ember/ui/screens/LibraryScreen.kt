package dev.senvor.ember.ui.screens

import androidx.compose.runtime.remember
import androidx.compose.runtime.mutableIntStateOf
import dev.senvor.ember.ui.wiggleOnChange
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistPlay
import androidx.compose.material.icons.rounded.ArrowDownward
import androidx.compose.material.icons.rounded.ArrowUpward
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.DownloadForOffline
import androidx.compose.material.icons.rounded.LibraryMusic
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.rounded.Shuffle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.EmptyNote
import dev.senvor.ember.ui.QueueIcon
import dev.senvor.ember.ui.TrackAction
import dev.senvor.ember.ui.TrackRow
import dev.senvor.ember.ui.songActions
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.Dim

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun LibraryScreen(
    vm: EmberViewModel,
    contentPadding: PaddingValues,
    tab: Int,
    onTab: (Int) -> Unit,
    share: (Track) -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        Text("Library", style = MaterialTheme.typography.headlineMedium,
            modifier = Modifier.statusBarsPadding().padding(start = 20.dp, top = 16.dp, bottom = 8.dp))
        PrimaryTabRow(selectedTabIndex = tab, containerColor = MaterialTheme.colorScheme.background,
            contentColor = Accent) {
            listOf("Queue", "Saved", "Playlists").forEachIndexed { i, label ->
                Tab(selected = tab == i, onClick = { onTab(i) },
                    text = { Text(label, style = MaterialTheme.typography.titleSmall) },
                    selectedContentColor = Accent, unselectedContentColor = Dim)
            }
        }
        when (tab) {
            0 -> QueueTab(vm, contentPadding, share)
            1 -> SavedTab(vm, contentPadding, share)
            else -> PlaylistsTab(vm, contentPadding)
        }
    }
}

@UnstableApi
@Composable
private fun QueueTab(vm: EmberViewModel, pad: PaddingValues, share: (Track) -> Unit) {
    val p by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    var naming by rememberSaveable { mutableStateOf(false) }

    if (p.queue.isEmpty()) {
        EmptyNote(QueueIcon, "Your queue is empty", "Play something from Home or Search and it lines up here.")
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        item {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(onClick = { naming = true }, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Rounded.Save, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                    Text("Save", maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
                FilledTonalButton(onClick = vm::clearUpcoming, enabled = p.index < p.queue.lastIndex, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Rounded.Close, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                    Text("Clear", maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
            }
        }
        itemsIndexed(p.queue, key = { i, t -> "$i-${t.id}" }) { i, t ->
            val isCurrent = i == p.index
            TrackRow(
                t, onClick = { vm.jumpTo(i) },
                playing = isCurrent, saved = t.id in saved,
                modifier = Modifier.alpha(if (i < p.index) 0.5f else 1f),
                actions = buildList {
                    if (i > 0) add(TrackAction("Move up", Icons.Rounded.ArrowUpward) { vm.move(i, i - 1) })
                    if (i < p.queue.lastIndex) add(TrackAction("Move down", Icons.Rounded.ArrowDownward) { vm.move(i, i + 1) })
                    if (!isCurrent) add(TrackAction("Remove from queue", Icons.Rounded.Delete) { vm.removeAt(i) })
                    add(TrackAction("Share", Icons.Rounded.Share) { share(t) })
                },
            )
        }
    }
    if (naming) NameDialog(onDismiss = { naming = false }) { vm.saveQueueAs(it); naming = false }
}

@UnstableApi
@Composable
private fun SavedTab(vm: EmberViewModel, pad: PaddingValues, share: (Track) -> Unit) {
    val saved by vm.saved.collectAsStateWithLifecycle()
    val p by vm.player.collectAsStateWithLifecycle()
    val list = saved.values.map { it.track }
    if (list.isEmpty()) {
        EmptyNote(Icons.Rounded.DownloadForOffline, "No saved songs yet",
            "Tap Download on any song to keep it. Saved songs play without internet.")
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        item {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(onClick = { vm.playAll(list) }) {
                    Icon(Icons.Rounded.PlayArrow, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)); Text("Play all")
                }
                var mixed by remember { mutableIntStateOf(0) }
                FilledTonalButton(onClick = { mixed++; vm.playAll(list, shuffle = true) }) {
                    Icon(Icons.Rounded.Shuffle, null, Modifier.size(18.dp).wiggleOnChange(mixed)); Spacer(Modifier.width(6.dp)); Text("Shuffle")
                }
            }
        }
        items(list, key = { "d" + it.id }) { t ->
            TrackRow(t, onClick = { vm.playAll(list, list.indexOf(t)) },
                modifier = Modifier.animateItem(),
                playing = t.id == p.current?.id, saved = true,
                actions = songActions(vm, t, saved = true, share = share))
        }
    }
}

@UnstableApi
@Composable
private fun PlaylistsTab(vm: EmberViewModel, pad: PaddingValues) {
    val lists by vm.playlists.collectAsStateWithLifecycle()
    if (lists.isEmpty()) {
        EmptyNote(Icons.Rounded.LibraryMusic, "No playlists yet",
            "Line up songs in your queue, then tap Save as playlist.")
        return
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = pad) {
        items(lists.entries.toList(), key = { "p" + it.key }) { (name, tracks) ->
            Row(
                Modifier.fillMaxWidth().clickable { vm.playAll(tracks) }
                    .padding(start = 16.dp, end = 4.dp, top = 8.dp, bottom = 8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(Modifier.size(56.dp).clip(RoundedCornerShape(8.dp)).background(Card)) {
                    tracks.firstOrNull()?.let { Art(it.smallArt, Modifier.size(56.dp)) }
                }
                Column(Modifier.weight(1f).padding(start = 12.dp)) {
                    Text(name, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text("${tracks.size} songs", style = MaterialTheme.typography.bodySmall, color = Dim)
                }
                IconButton(onClick = { vm.playAll(tracks) }) { Icon(Icons.AutoMirrored.Rounded.PlaylistPlay, "Play", tint = Accent) }
                IconButton(onClick = { vm.deletePlaylist(name) }) { Icon(Icons.Rounded.Delete, "Delete", tint = Dim) }
            }
        }
    }
}

@Composable
private fun NameDialog(onDismiss: () -> Unit, onSave: (String) -> Unit) {
    var name by rememberSaveable { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Save queue as playlist") },
        text = {
            OutlinedTextField(name, { name = it }, singleLine = true, placeholder = { Text("Playlist name") })
        },
        confirmButton = { TextButton(onClick = { onSave(name) }, enabled = name.isNotBlank()) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}
