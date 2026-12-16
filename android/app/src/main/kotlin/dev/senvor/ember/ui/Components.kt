package dev.senvor.ember.ui

import dev.senvor.ember.ui.theme.Fg
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistAdd
import androidx.compose.material.icons.automirrored.rounded.QueueMusic
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.FavoriteBorder
import androidx.compose.material.icons.rounded.DownloadDone
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.MoreVert
import androidx.compose.material.icons.rounded.Radio
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material.icons.automirrored.rounded.PlaylistPlay
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.graphics.drawable.toBitmap
import androidx.palette.graphics.Palette
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.SubcomposeAsyncImage
import coil.imageLoader
import coil.request.ImageRequest
import coil.request.SuccessResult
import dev.senvor.ember.R
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Card
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Mono
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** A cover with a soft flame placeholder while it loads (or when there's no net). */
@Composable
fun Art(url: String, modifier: Modifier = Modifier, corner: Dp = 8.dp) {
    SubcomposeAsyncImage(
        model = ImageRequest.Builder(LocalContext.current).data(url).crossfade(150).build(),
        contentDescription = null,
        contentScale = ContentScale.Crop,
        modifier = modifier.clip(RoundedCornerShape(corner)).background(Card),
        loading = { ArtPlaceholder() },
        error = { ArtPlaceholder() },
    )
}

@Composable
private fun ArtPlaceholder() {
    Box(
        Modifier.fillMaxSize().background(
            Brush.linearGradient(listOf(Color(0xFF3A3A3A), Color(0xFF282828)))
        ),
        contentAlignment = Alignment.Center
    ) {
        Image(
            painterResource(R.drawable.ic_notification), null,
            modifier = Modifier.fillMaxSize(0.38f).alpha(0.35f)
        )
    }
}

/** The cover's most vivid colour, for tinting Now Playing. */
@Composable
fun rememberArtColor(url: String?, fallback: Color = Accent): Color {
    val ctx = LocalContext.current
    var color by remember { mutableStateOf(fallback) }
    LaunchedEffect(url) {
        if (url == null) { color = fallback; return@LaunchedEffect }
        val c = withContext(Dispatchers.IO) {
            runCatching {
                val req = ImageRequest.Builder(ctx).data(url).size(96).allowHardware(false).build()
                val res = ctx.imageLoader.execute(req) as? SuccessResult ?: return@runCatching null
                val p = Palette.from(res.drawable.toBitmap()).generate()
                (p.vibrantSwatch ?: p.lightVibrantSwatch ?: p.dominantSwatch)?.rgb?.let { Color(it) }
            }.getOrNull()
        }
        color = c ?: fallback
    }
    return animateColorAsState(color, tween(600), label = "artColor").value
}

/**
 * A cover colour that is safe to put behind white text: never near-black (where
 * dark icons vanish) and never bright (where light text vanishes). Lightness is
 * held between 20% and 36%, saturation capped, so the player keeps its colour.
 */
fun Color.forBackdrop(): Color {
    val hsl = FloatArray(3)
    androidx.core.graphics.ColorUtils.colorToHSL(this.toArgb(), hsl)
    hsl[1] = hsl[1].coerceAtMost(0.8f)
    hsl[2] = hsl[2].coerceIn(0.20f, 0.36f)
    // HSL lightness alone lets yellows and greens get too bright for white text:
    // darken until white reads at 4.5:1, but never below the minimum lightness floor.
    var c = androidx.core.graphics.ColorUtils.HSLToColor(hsl)
    while (androidx.core.graphics.ColorUtils.calculateContrast(android.graphics.Color.WHITE, c) < 4.5 && hsl[2] > 0.16f) {
        hsl[2] -= 0.02f
        c = androidx.core.graphics.ColorUtils.HSLToColor(hsl)
    }
    return Color(c)
}

data class TrackAction(val label: String, val icon: ImageVector, val onClick: () -> Unit)

@Composable
fun TrackRow(
    track: Track,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    playing: Boolean = false,
    saved: Boolean = false,
    liked: Boolean = false,
    progress: Float? = null,
    actions: List<TrackAction> = emptyList(),
    leading: (@Composable () -> Unit)? = null,
) {
    val press = remember { androidx.compose.foundation.interaction.MutableInteractionSource() }
    Row(
        modifier
            .fillMaxWidth()
            .pressScale(press, 0.97f)
            .clickable(interactionSource = press, indication = androidx.compose.material3.ripple(), onClick = onClick)
            .padding(start = 16.dp, end = 4.dp, top = 6.dp, bottom = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        leading?.invoke()
        Box {
            Art(track.smallArt, Modifier.size(48.dp), corner = 8.dp)
            if (playing) {
                Box(
                    Modifier.size(48.dp).clip(RoundedCornerShape(8.dp))
                        .background(Color.Black.copy(alpha = 0.55f)),
                    contentAlignment = Alignment.Center
                ) { PlayingBars() }
            }
        }
        Column(Modifier.weight(1f).padding(start = 12.dp)) {
            Text(
                track.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
                color = if (playing) Accent else MaterialTheme.colorScheme.onSurface
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (liked) {
                    Icon(Icons.Rounded.Favorite, "Liked", tint = Accent, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(4.dp))
                }
                if (saved) {
                    Icon(Icons.Rounded.DownloadDone, "Saved", tint = Accent, modifier = Modifier.size(14.dp))
                    Spacer(Modifier.width(4.dp))
                }
                Text(
                    track.artist, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodySmall, color = Dim,
                    modifier = Modifier.weight(1f, fill = false)
                )
                if (track.duration.isNotBlank()) {
                    Text(
                        "  ·  ${track.duration}", style = MaterialTheme.typography.bodySmall,
                        color = Dim, fontFamily = Mono, fontSize = 11.sp, maxLines = 1
                    )
                }
            }
        }
        if (progress != null) {
            CircularProgressIndicator(
                progress = { progress }, strokeWidth = 2.dp,
                modifier = Modifier.padding(horizontal = 12.dp).size(18.dp), color = Accent
            )
        }
        if (actions.isNotEmpty()) {
            var open by remember { mutableStateOf(false) }
            Box {
                IconButton(onClick = { open = true }) {
                    Icon(Icons.Rounded.MoreVert, "More", tint = Dim)
                }
                DropdownMenu(open, onDismissRequest = { open = false }) {
                    actions.forEach { a ->
                        // Words only in menus: an icon beside its own word says it twice.
                        DropdownMenuItem(
                            text = { Text(a.label) },
                            onClick = { open = false; a.onClick() }
                        )
                    }
                }
            }
        }
    }
}

/** The usual menu for a song anywhere in the app. */
@Composable
fun songActions(
    vm: EmberViewModel,
    track: Track,
    saved: Boolean,
    share: (Track) -> Unit,
): List<TrackAction> {
  val likedSongs by vm.liked.collectAsStateWithLifecycle()
  val isLiked = likedSongs.any { it.id == track.id }
  return buildList {
    add(TrackAction("Play next", Icons.AutoMirrored.Rounded.PlaylistPlay) { vm.playNext(track) })
    add(TrackAction("Add to queue", Icons.AutoMirrored.Rounded.PlaylistAdd) { vm.enqueue(track) })
    add(TrackAction("Start radio", Icons.Rounded.Radio) { vm.startRadio(track) })
    if (isLiked) add(TrackAction("Unlike", Icons.Rounded.Favorite) { vm.toggleLike(track) })
    else add(TrackAction("Like", Icons.Rounded.FavoriteBorder) { vm.toggleLike(track) })
    if (saved) add(TrackAction("Remove download", Icons.Rounded.Delete) { vm.deleteDownload(track.id) })
    else add(TrackAction("Download", Icons.Rounded.Download) { vm.download(track) })
    add(TrackAction("Share", Icons.Rounded.Share) { share(track) })
  }
}

/** Three bouncing bars, the "now playing" mark. */
@Composable
fun PlayingBars(color: Color = Accent, height: Dp = 16.dp) {
    val t = rememberInfiniteTransition(label = "bars")
    Row(horizontalArrangement = Arrangement.spacedBy(2.dp), verticalAlignment = Alignment.Bottom,
        modifier = Modifier.height(height)) {
        listOf(380, 520, 440).forEachIndexed { i, ms ->
            val h by t.animateFloat(
                initialValue = 0.25f, targetValue = 1f,
                animationSpec = infiniteRepeatable(tween(ms), RepeatMode.Reverse), label = "bar$i"
            )
            // Scaled in the draw layer, not resized: no relayout on every frame.
            Box(
                Modifier.width(3.dp).height(height)
                    .graphicsLayer { scaleY = h; transformOrigin = androidx.compose.ui.graphics.TransformOrigin(0.5f, 1f) }
                    .clip(RoundedCornerShape(2.dp)).background(color)
            )
        }
    }
}


@Composable
fun SectionTitle(
    text: String,
    modifier: Modifier = Modifier,
    subtitle: String? = null,
    trailing: (@Composable () -> Unit)? = null,
) {
    // Big bold header with an optional small grey line above it, like Spotify's shelves.
    // The trailing action (Play all) sits on the title's line, centred with it.
    Column(modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 24.dp, bottom = 12.dp)) {
        if (subtitle != null) Text(subtitle, style = MaterialTheme.typography.labelMedium, color = Dim,
            maxLines = 1, overflow = TextOverflow.Ellipsis)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold,
                color = Fg, maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
            trailing?.invoke()
        }
    }
}

/** A colour from the cover fading down into the page, for playlist and artist headers. */
@Composable
fun ArtHeaderGradient(art: String?, modifier: Modifier = Modifier, height: Dp? = 260.dp) {
    val c = rememberArtColor(art).forBackdrop()
    Box(modifier.fillMaxWidth().then(if (height != null) Modifier.height(height) else Modifier).background(
        Brush.verticalGradient(listOf(c.copy(alpha = 0.85f), c.copy(alpha = 0.35f), Color.Transparent))))
}

@Composable
fun EmptyNote(icon: ImageVector, title: String, body: String, modifier: Modifier = Modifier) {
    Column(
        modifier.fillMaxWidth().enterRise().padding(horizontal = 40.dp, vertical = 48.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        Icon(icon, null, tint = Accent.copy(alpha = 0.8f), modifier = Modifier.size(44.dp))
        Spacer(Modifier.height(14.dp))
        Text(title, style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(6.dp))
        Text(body, style = MaterialTheme.typography.bodyMedium, color = Dim,
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

/** A grey pulsing block shown while something loads. */
@Composable
fun Skeleton(modifier: Modifier) {
    val t = rememberInfiniteTransition(label = "sk")
    val a by t.animateFloat(0.55f, 1f, infiniteRepeatable(tween(800), RepeatMode.Reverse), label = "a")
    // CardHigh, not Card: the shimmer has to show on the dark background, not melt into it.
    Box(modifier.clip(RoundedCornerShape(8.dp)).background(dev.senvor.ember.ui.theme.CardHigh.copy(alpha = a)))
}

val QueueIcon = Icons.AutoMirrored.Rounded.QueueMusic
