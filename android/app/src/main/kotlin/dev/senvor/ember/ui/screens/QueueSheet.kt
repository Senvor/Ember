package dev.senvor.ember.ui.screens

import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.Orientation
import androidx.compose.foundation.gestures.draggable
import androidx.compose.foundation.gestures.rememberDraggableState
import androidx.compose.foundation.gestures.detectVerticalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.DragHandle
import androidx.compose.material.icons.rounded.KeyboardArrowDown
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.Art
import dev.senvor.ember.ui.PlayingBars
import dev.senvor.ember.ui.PlayerState
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Fg
import dev.senvor.ember.ui.theme.OnGlass
import dev.senvor.ember.ui.theme.Panel
import kotlin.math.roundToInt

private val ROW = 64.dp

/**
 * YouTube Music-style "Up next" sheet that rises over Now Playing.
 * [progress] runs 0 (closed) to 1 (open) and follows the finger; the parent
 * owns it so a swipe up anywhere on the player can pull the sheet.
 * In the list: tap a song to jump to it, drag the handle to reorder,
 * swipe a row sideways to remove it. Swipe the sheet down to close.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun QueueSheet(
    p: PlayerState,
    progress: Float,
    /** The fully open value: 1 for a two-state sheet, 2 for closed / half / full. */
    maxProgress: Float = 1f,
    sheetHeightPx: Float,
    tint: Color,
    /** A drag on the sheet began / moved by dy px (down positive) / ended at velocity px/s. */
    onDragStart: () -> Unit,
    onDrag: (Float) -> Unit,
    onRelease: (Float) -> Unit,
    /** Animate to 0 (closed) or 1 (open), for the close button. */
    onSettle: (Float) -> Unit,
    onJump: (Int) -> Unit,
    onMove: (Int, Int) -> Unit,
    onRemove: (Int) -> Unit,
    onClearUpcoming: () -> Unit,
    modifier: Modifier = Modifier,
    /** The live progress. [progress] only updates on recomposition, so a fast swipe
     *  (several drag events per frame) read a stale value and the sheet barely moved. */
    current: () -> Float = { progress },
    /** Pixels of the sheet below the bottom of the screen (half open), added to the list's end. */
    hiddenBottomPx: Float = 0f,
) {
    val density = LocalDensity.current
    val rowPx = with(density) { ROW.toPx() }
    val liveProgress by rememberUpdatedState(current)

    // Local copy of the queue so a drop shows straight away, before the player confirms it.
    var order by remember { mutableStateOf(p.queue) }
    var currentIndex by remember { mutableStateOf(p.index) }
    LaunchedEffect(p.queue, p.index) { order = p.queue; currentIndex = p.index }

    var dragging by remember { mutableStateOf<Int?>(null) }
    var dragOffset by remember { mutableFloatStateOf(0f) }
    val target = dragging?.let { (it + (dragOffset / rowPx).roundToInt()).coerceIn(0, order.lastIndex) }

    val list = rememberLazyListState()
    LaunchedEffect(progress > 0.5f) {
        if (progress > 0.5f && currentIndex >= 0) list.scrollToItem(currentIndex.coerceAtLeast(0))
    }

    // Nested scroll: a list scrolled down scrolls back up first; once it is at the top,
    // the rest of a downward pull moves the whole sheet 1:1, and an upward pull on a
    // partly open sheet opens it before the list scrolls. Letting go settles by velocity.
    val pullDown = remember(sheetHeightPx) {
        object : NestedScrollConnection {
            var pulling = false
            override fun onPreScroll(available: Offset, source: NestedScrollSource): Offset {
                if (source == NestedScrollSource.UserInput && available.y < 0 && liveProgress() < maxProgress) {
                    if (!pulling) { pulling = true; onDragStart() }
                    onDrag(available.y)
                    return Offset(0f, available.y)
                }
                return Offset.Zero
            }

            override fun onPostScroll(consumed: Offset, available: Offset, source: NestedScrollSource): Offset {
                if (available.y > 0 && source == NestedScrollSource.UserInput) {
                    if (!pulling) { pulling = true; onDragStart() }
                    onDrag(available.y)
                    return Offset(0f, available.y)
                }
                return Offset.Zero
            }

            override suspend fun onPreFling(available: Velocity): Velocity {
                if (pulling || liveProgress() < maxProgress) {
                    pulling = false
                    onRelease(available.y)
                    return available
                }
                return Velocity.Zero
            }
        }
    }

    Column(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(topStart = 26.dp, topEnd = 26.dp))
            .background(Panel)
            .background(Brush.verticalGradient(listOf(tint.copy(alpha = 0.28f), Color.Transparent), endY = 420f))
            .testTag("queueSheet")
    ) {
        // Header: grab here to drag the sheet down
        Column(
            Modifier.fillMaxWidth()
                .draggable(
                    rememberDraggableState { dy -> onDrag(dy) },
                    Orientation.Vertical,
                    onDragStarted = { onDragStart() },
                    onDragStopped = { v -> onRelease(v) },
                )
                .testTag("queueHandle")
                .padding(top = 10.dp, bottom = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box(Modifier.width(40.dp).height(4.dp).clip(RoundedCornerShape(2.dp)).background(OnGlass.copy(alpha = 0.6f)))
            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp, top = 6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Up next", style = MaterialTheme.typography.titleLarge, color = Fg)
                    val left = (order.size - currentIndex - 1).coerceAtLeast(0)
                    Text(if (left == 1) "1 song after this one" else "$left songs after this one",
                        style = MaterialTheme.typography.bodySmall, color = OnGlass)
                }
                if (currentIndex < order.lastIndex) {
                    TextButton(onClick = onClearUpcoming) { Text("Clear", color = Accent) }
                }
                IconButton(onClick = { onSettle(0f) }, modifier = Modifier.testTag("queueClose")) {
                    Icon(Icons.Rounded.KeyboardArrowDown, "Close queue", tint = Fg)
                }
            }
        }

        LazyColumn(
            state = list,
            modifier = Modifier.fillMaxSize().nestedScroll(pullDown),
            contentPadding = PaddingValues(bottom = 24.dp + with(density) { hiddenBottomPx.toDp() }),
        ) {
            val counts = HashMap<String, Int>()
            val keys = order.map { t -> val n = counts.merge(t.id, 1, Int::plus) ?: 1; "${t.id}#$n" }
            itemsIndexed(order, key = { i, _ -> keys[i] }) { i, t ->
                val isCurrent = i == currentIndex
                val shiftTarget = when {
                    dragging == null || target == null || i == dragging -> 0f
                    dragging!! < i && i <= target -> -rowPx
                    target <= i && i < dragging!! -> rowPx
                    else -> 0f
                }
                val shift by animateFloatAsState(shiftTarget,
                    if (dragging == null) snap() else spring(stiffness = Spring.StiffnessMediumLow), label = "shift")
                val lifted = i == dragging
                val idxNow by rememberUpdatedState(i)
                val currentNow by rememberUpdatedState(isCurrent)
                val dismiss = rememberSwipeToDismissBoxState(
                    confirmValueChange = { v ->
                        if (v != SwipeToDismissBoxValue.Settled && !currentNow) { onRemove(idxNow); true } else false
                    },
                    positionalThreshold = { it * 0.4f },
                )
                SwipeToDismissBox(
                    state = dismiss,
                    enableDismissFromStartToEnd = !isCurrent,
                    enableDismissFromEndToStart = !isCurrent,
                    backgroundContent = {
                        Row(
                            Modifier.fillMaxSize().background(Accent.copy(alpha = 0.85f)).padding(horizontal = 24.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = if (dismiss.dismissDirection == SwipeToDismissBoxValue.StartToEnd)
                                Arrangement.Start else Arrangement.End,
                        ) { Icon(Icons.Rounded.Delete, "Remove", tint = Color.Black) }
                    },
                    modifier = Modifier
                        .zIndex(if (lifted) 1f else 0f)
                        .graphicsLayer {
                            translationY = if (lifted) dragOffset else shift
                            val s = if (lifted) 1.03f else 1f
                            scaleX = s; scaleY = s
                            shadowElevation = if (lifted) 16f else 0f
                        }
                        .testTag("queueRow"),
                ) {
                    QueueRow(t, isCurrent, i < currentIndex, lifted,
                        onClick = { onJump(i) },
                        handle = Modifier.pointerInput(keys[i]) {
                            detectDragGestures(
                                onDragStart = { dragging = order.indexOfFirst { it === t }.takeIf { it >= 0 } ?: i; dragOffset = 0f },
                                onDragEnd = {
                                    val from = dragging
                                    val to = from?.let { (it + (dragOffset / rowPx).roundToInt()).coerceIn(0, order.lastIndex) }
                                    if (from != null && to != null && to != from) {
                                        val m = order.toMutableList()
                                        m.add(to, m.removeAt(from))
                                        currentIndex = when {
                                            currentIndex == from -> to
                                            from < currentIndex && currentIndex <= to -> currentIndex - 1
                                            to <= currentIndex && currentIndex < from -> currentIndex + 1
                                            else -> currentIndex
                                        }
                                        order = m
                                        onMove(from, to)
                                    }
                                    dragging = null; dragOffset = 0f
                                },
                                onDragCancel = { dragging = null; dragOffset = 0f },
                            ) { change, amount ->
                                change.consume()
                                dragOffset += amount.y
                            }
                        })
                }
            }
        }
    }
}

@Composable
private fun QueueRow(
    t: Track, current: Boolean, played: Boolean, lifted: Boolean,
    onClick: () -> Unit, handle: Modifier,
) {
    Row(
        Modifier.fillMaxWidth().height(ROW)
            // Opaque first, so the red swipe-to-remove layer never shows through.
            .background(if (lifted) dev.senvor.ember.ui.theme.CardHigh else Panel)
            .background(if (current) Accent.copy(alpha = 0.14f) else Color.Transparent)
            .clickable(onClick = onClick)
            .padding(start = 16.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box {
            Art(t.smallArt, Modifier.size(46.dp), corner = 6.dp)
            if (current) Box(Modifier.size(46.dp).clip(RoundedCornerShape(6.dp)).background(Color.Black.copy(alpha = 0.5f)),
                contentAlignment = Alignment.Center) { PlayingBars() }
        }
        Column(Modifier.weight(1f).padding(horizontal = 12.dp)) {
            Text(t.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold,
                color = when { current -> Accent; played -> Fg.copy(alpha = 0.7f); else -> Fg })
            Text(t.artist, maxLines = 1, overflow = TextOverflow.Ellipsis,
                style = MaterialTheme.typography.bodySmall, color = if (played) OnGlass.copy(alpha = 0.75f) else OnGlass)
        }
        Box(handle.size(48.dp).testTag("queueHandle"), contentAlignment = Alignment.Center) {
            Icon(Icons.Rounded.DragHandle, "Drag to reorder", tint = OnGlass)
        }
        Spacer(Modifier.width(4.dp))
    }
}
