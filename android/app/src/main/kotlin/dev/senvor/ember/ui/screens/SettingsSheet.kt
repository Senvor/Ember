package dev.senvor.ember.ui.screens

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
        Column(Modifier.navigationBarsPadding().padding(bottom = 16.dp)) {
            Text("Settings", style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.padding(start = 24.dp, bottom = 8.dp))
            Toggle(Icons.Rounded.DataSaverOn, "Data saver",
                "Lighter audio on mobile data. Wi-Fi always gets full quality.", s.dataSaver, vm::setDataSaver)
            Toggle(Icons.Rounded.AllInclusive, "Auto play",
                "When the queue runs out, keep going with related songs.", s.autoplay, vm::setAutoplay)
            Toggle(Icons.Rounded.BlurOn, "Glass",
                "Blur the cover behind Now Playing.", s.glass, vm::setGlass)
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
