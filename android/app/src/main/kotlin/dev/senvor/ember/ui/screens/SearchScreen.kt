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
        if (s.suggestions.isNotEmpty()) {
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
        modifier.fillMaxWidth().clickable(onClick = onPick).padding(start = 20.dp, end = 4.dp, top = 2.dp, bottom = 2.dp),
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
