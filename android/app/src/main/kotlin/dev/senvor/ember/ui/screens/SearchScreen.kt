package dev.senvor.ember.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
) {
    val s by vm.search.collectAsStateWithLifecycle()
    val player by vm.player.collectAsStateWithLifecycle()
    val saved by vm.saved.collectAsStateWithLifecycle()
    val downloading by vm.downloading.collectAsStateWithLifecycle()
    val fm = LocalFocusManager.current

    LazyColumn(Modifier.fillMaxSize(), contentPadding = contentPadding) {
        item {
            Text("Search", style = MaterialTheme.typography.headlineMedium,
                modifier = Modifier.statusBarsPadding().padding(start = 20.dp, top = 16.dp, bottom = 12.dp))
        }
        item {
            TextField(
                value = s.query,
                onValueChange = vm::setQuery,
                placeholder = { Text("Songs, artists, moods") },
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
            Box(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp)) {
                if (s.loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = Accent, trackColor = Card)
            }
        }
        when {
            s.error != null -> item { EmptyNote(Icons.Rounded.CloudOff, "No connection", s.error!!) }
            s.results.isEmpty() && s.searched && !s.loading -> item {
                EmptyNote(Icons.Rounded.SearchOff, "Nothing found", "Try a different spelling or just the artist's name.")
            }
            s.results.isEmpty() -> {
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
                                colors = SuggestionChipDefaults.suggestionChipColors(containerColor = Card),
                                border = null,
                                shape = RoundedCornerShape(20.dp)
                            )
                        }
                    }
                }
            }
            else -> items(s.results, key = { "s" + it.id }) { t ->
                TrackRow(
                    t, onClick = { vm.play(t); fm.clearFocus() },
                    playing = t.id == player.current?.id,
                    saved = t.id in saved,
                    progress = downloading[t.id],
                    actions = songActions(vm, t, t.id in saved, share),
                    modifier = Modifier.animateItem().enterRise(s.results.indexOf(t)).testTag("result")
                )
            }
        }
    }
}
