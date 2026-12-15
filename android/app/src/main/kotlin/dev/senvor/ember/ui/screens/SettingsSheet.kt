package dev.senvor.ember.ui.screens

import androidx.compose.foundation.shape.RoundedCornerShape
import dev.senvor.ember.ui.theme.Fg
import dev.senvor.ember.ui.theme.Card
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AllInclusive
import androidx.compose.material.icons.rounded.BlurOn
import androidx.compose.material.icons.rounded.BugReport
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material.icons.rounded.MusicNote
import androidx.compose.material.icons.rounded.OfflinePin
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material.icons.rounded.Wifi
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import kotlin.math.roundToInt
import androidx.compose.material.icons.rounded.DataSaverOn
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material3.TextButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.foundation.horizontalScroll
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.media3.common.util.UnstableApi
import dev.senvor.ember.BuildConfig
import dev.senvor.ember.ui.EmberViewModel
import dev.senvor.ember.ui.theme.Accent
import dev.senvor.ember.ui.theme.Dim
import dev.senvor.ember.ui.theme.Panel

@OptIn(ExperimentalMaterial3Api::class)
@UnstableApi
@Composable
fun SettingsSheet(vm: EmberViewModel, onDismiss: () -> Unit, openUrl: (String) -> Unit) {
    val s by vm.settings.collectAsStateWithLifecycle()
    ModalBottomSheet(onDismissRequest = onDismiss, containerColor = Panel) {
        Column(Modifier.navigationBarsPadding().padding(bottom = 16.dp)
            .verticalScroll(androidx.compose.foundation.rememberScrollState())) {
            Text("Settings", style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(start = 24.dp, bottom = 8.dp))
            Toggle(Icons.Rounded.DataSaverOn, "Data saver",
                "Lighter audio on mobile data. Wi-Fi always gets full quality.", s.dataSaver, vm::setDataSaver)
            Toggle(Icons.Rounded.AllInclusive, "Auto play",
                "When the queue runs out, keep going with related songs.", s.autoplay, vm::setAutoplay)
            Toggle(Icons.Rounded.BlurOn, "Glass",
                "Blur the cover behind Now Playing.", s.glass, vm::setGlass)
            Toggle(Icons.Rounded.GraphicEq, "Even out volume",
                "Uses YouTube's loudness for each song so nothing is suddenly loud or quiet.", s.normalize, vm::setNormalize)
            CrossfadeRow(s.crossfadeSec, vm::setCrossfade)
            Toggle(Icons.Rounded.OfflinePin, "Smart offline",
                "Keeps today's Daily Mix and On repeat downloaded in the background, so they play without internet.",
                s.autoOffline, vm::setAutoOffline)
            // Slides open instead of popping in under the switch.
            AnimatedVisibility(s.autoOffline, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
                Column {
                    Toggle(Icons.Rounded.Wifi, "Only on Wi-Fi",
                        "Don't use mobile data for Smart offline.", s.offlineWifiOnly, vm::setOfflineWifiOnly)
                    CapRow(s.offlineCapMb, vm::setOfflineCap)
                }
            }
            LastFmRow(vm)
            UpdateRow(vm)
            Row(
                Modifier.fillMaxWidth().clickable { openUrl("https://github.com/Senvor/Ember/issues/new/choose") }
                    .padding(horizontal = 24.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(Icons.Rounded.BugReport, null, tint = Dim)
                Spacer(Modifier.width(16.dp))
                Text("Report a problem", style = MaterialTheme.typography.titleSmall)
            }
            Row(
                Modifier.fillMaxWidth().clickable { openUrl("https://github.com/Senvor/Ember") }
                    .padding(horizontal = 24.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(Icons.Rounded.Info, null, tint = Dim)
                Spacer(Modifier.width(16.dp))
                Column {
                    Text("Ember ${BuildConfig.VERSION_NAME}", style = MaterialTheme.typography.titleSmall)
                    Text("Your taste and downloads stay on this phone.", style = MaterialTheme.typography.bodySmall, color = Dim)
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

@Composable
private fun CrossfadeRow(sec: Int, set: (Int) -> Unit) {
    var v by remember(sec) { mutableFloatStateOf(sec.toFloat()) }
    Row(Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(Icons.Rounded.Tune, null, tint = if (sec > 0) Accent else Dim)
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text("Crossfade", style = MaterialTheme.typography.titleSmall)
            Text(if (v.roundToInt() == 0) "Off. Songs play gapless, one straight into the next."
                else "${v.roundToInt()} s: the end of a song fades into the next.",
                style = MaterialTheme.typography.bodySmall, color = Dim)
            Slider(v, { v = it }, valueRange = 0f..8f, steps = 7,
                onValueChangeFinished = { set(v.roundToInt()) },
                colors = SliderDefaults.colors(thumbColor = Accent, activeTrackColor = Accent,
                    inactiveTrackColor = Color.White.copy(alpha = 0.3f)),
                modifier = Modifier.testTag("crossfade"))
        }
    }
}

@Composable
private fun CapRow(mb: Int, set: (Int) -> Unit) {
    // Scrolls sideways on narrow phones instead of squashing the last chip off screen.
    Row(Modifier.fillMaxWidth().horizontalScroll(androidx.compose.foundation.rememberScrollState())
            .padding(start = 64.dp, end = 16.dp, bottom = 8.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("Up to", style = MaterialTheme.typography.bodySmall, color = Dim)
        listOf(250, 500, 1000, 2000).forEach { n ->
            FilterChip(selected = mb == n, onClick = { set(n) },
                label = { Text(if (n >= 1000) "${n / 1000} GB" else "$n MB") },
                colors = FilterChipDefaults.filterChipColors(containerColor = Card, labelColor = Fg,
                    selectedContainerColor = Color.White, selectedLabelColor = Color.Black),
                shape = RoundedCornerShape(20.dp), border = null)
        }
    }
}

@UnstableApi
@Composable
private fun LastFmRow(vm: EmberViewModel) {
    val st by vm.lastfm.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { vm.refreshLastfm() }
    var open by rememberSaveable { mutableStateOf(false) }
    Row(
        Modifier.fillMaxWidth().clickable { open = !open }.padding(horizontal = 24.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(Icons.Rounded.MusicNote, null, tint = if (st.on && st.linked) Accent else Dim)
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text("Last.fm scrobbling", style = MaterialTheme.typography.titleSmall)
            Text(when {
                st.linked && st.on -> "Scrobbling as ${st.user}"
                st.linked -> "Linked to ${st.user}, paused"
                else -> "Off. Link your account with your own API key."
            } + if (st.pending > 0) " · ${st.pending} waiting to send" else "",
                style = MaterialTheme.typography.bodySmall, color = Dim)
        }
        if (st.linked) Switch(st.on, vm::lastfmSetOn, colors = SwitchDefaults.colors(
            checkedThumbColor = Color.Black, checkedTrackColor = Accent))
    }
    AnimatedVisibility(open, enter = expandVertically() + fadeIn(), exit = shrinkVertically() + fadeOut()) {
        LastFmForm(vm, st)
    }
}

@UnstableApi
@Composable
private fun LastFmForm(vm: EmberViewModel, st: dev.senvor.ember.data.LastFmStatus) {
    var key by rememberSaveable { mutableStateOf("") }
    var secret by rememberSaveable { mutableStateOf("") }
    var user by rememberSaveable { mutableStateOf(st.user) }
    var pass by remember { mutableStateOf("") }
    var msg by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().padding(start = 64.dp, end = 24.dp, bottom = 8.dp)) {
        if (st.linked) {
            TextButton(onClick = vm::lastfmLogout) { Text("Unlink ${st.user}", color = Accent) }
            return@Column
        }
        Text("Get a key at last.fm/api/account/create. Only a session key is kept; your password is never saved.",
            style = MaterialTheme.typography.bodySmall, color = Dim)
        OutlinedTextField(key, { key = it }, label = { Text("API key") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(secret, { secret = it }, label = { Text("Shared secret") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        OutlinedTextField(user, { user = it }, label = { Text("Username") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(pass, { pass = it }, label = { Text("Password") }, singleLine = true,
            visualTransformation = PasswordVisualTransformation(), modifier = Modifier.fillMaxWidth())
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(
                onClick = {
                    busy = true; msg = null
                    vm.lastfmLogin(key, secret, user, pass) { err -> busy = false; msg = err; if (err == null) pass = "" }
                },
                enabled = !busy && key.isNotBlank() && secret.isNotBlank() && user.isNotBlank() && pass.isNotBlank()
            ) { Text(if (busy) "Linking…" else "Link account", color = Accent) }
            msg?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Accent) }
        }
    }
}

@Composable
private fun Toggle(icon: ImageVector, title: String, body: String, on: Boolean, set: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable { set(!on) }.padding(horizontal = 24.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(icon, null, tint = if (on) Accent else Dim)
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.titleSmall)
            Text(body, style = MaterialTheme.typography.bodySmall, color = Dim)
        }
        Spacer(Modifier.width(12.dp))
        Switch(on, set, colors = SwitchDefaults.colors(
            checkedThumbColor = Color.Black, checkedTrackColor = Accent))
    }
}

@UnstableApi
@Composable
private fun UpdateRow(vm: EmberViewModel) {
    val update by vm.update.collectAsStateWithLifecycle()
    val step by vm.updateStep.collectAsStateWithLifecycle()
    val u = update
    Row(
        Modifier.fillMaxWidth().padding(start = 24.dp, end = 12.dp, top = 8.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Icon(Icons.Rounded.SystemUpdate, null, tint = if (u != null) Accent else Dim)
        Spacer(Modifier.width(16.dp))
        Column(Modifier.weight(1f)) {
            Text(if (u != null) "Ember ${u.tag} is ready" else "Updates", style = MaterialTheme.typography.titleSmall)
            val line = when (val st = step) {
                is EmberViewModel.UpdateStep.Checking -> "Checking…"
                is EmberViewModel.UpdateStep.Downloading -> "Downloading ${(st.progress * 100).toInt()}%"
                is EmberViewModel.UpdateStep.Failed -> st.why
                is EmberViewModel.UpdateStep.UpToDate -> "You're on the latest version (${BuildConfig.VERSION_NAME})."
                else -> "You have ${BuildConfig.VERSION_NAME}."
            }
            Text(line, style = MaterialTheme.typography.bodySmall, color = Dim)
            (step as? EmberViewModel.UpdateStep.Downloading)?.let {
                LinearProgressIndicator(progress = { it.progress }, color = Accent,
                    modifier = Modifier.fillMaxWidth().padding(top = 4.dp))
            }
        }
        Spacer(Modifier.width(8.dp))
        if (u != null) TextButton(onClick = vm::installUpdate,
            enabled = step !is EmberViewModel.UpdateStep.Downloading) { Text("Update") }
        else TextButton(onClick = vm::checkForUpdates,
            enabled = step !is EmberViewModel.UpdateStep.Checking) { Text("Check") }
    }
}
