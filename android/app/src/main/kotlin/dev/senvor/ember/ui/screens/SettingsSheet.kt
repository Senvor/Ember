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
