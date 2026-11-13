package com.tracklet.android

import android.os.Build
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun SyncScreen() {
    val context = LocalContext.current
    val settings = remember { SyncSettings(context) }
    var paired by remember { mutableStateOf(settings.isPaired) }

    if (paired) {
        PairedScreen(settings) {
            settings.forget()
            Sync.cancel(context)
            paired = false
        }
    } else {
        PairingScreen(settings) {
            Sync.schedule(context)
            paired = true
        }
    }
}

@Composable
private fun PairingScreen(settings: SyncSettings, onPaired: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var searching by remember { mutableStateOf(false) }
    var found by remember { mutableStateOf<List<FoundComputer>>(emptyList()) }
    var selected by remember { mutableStateOf<FoundComputer?>(null) }
    var manualHost by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }

    fun search() {
        scope.launch {
            searching = true
            found = withContext(Dispatchers.IO) { runCatching { SyncClient.discover() }.getOrDefault(emptyList()) }
            selected = found.firstOrNull()
            searching = false
        }
    }

    fun connect() {
        scope.launch {
            busy = true
            error = null
            val target = selected ?: parseAddress(manualHost)
            try {
                val result = withContext(Dispatchers.IO) {
                    SyncClient.pair(target.host, target.port, code, Build.MODEL, DeviceId.get(context))
                }
                settings.host = target.host
                settings.port = target.port
                settings.computerName = target.name.ifBlank { null }
                settings.token = result.token
                settings.deviceName = result.deviceName
                Sync.run(context)
                onPaired()
            } catch (e: IOException) {
                error = if (e is SyncException) e.message else "Не удалось связаться с компьютером"
            } finally {
                busy = false
            }
        }
    }

    LaunchedEffect(Unit) { search() }

    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text("Подключение к компьютеру", fontSize = 26.sp, fontWeight = FontWeight.Bold)
        Text(
            "На компьютере откройте Tracklet → «Устройства» → «Добавить устройство» и введите показанный код. " +
                "Телефон и компьютер должны быть в одной Wi-Fi сети.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (searching) {
            Text("Ищем компьютер в сети…", color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else if (found.isEmpty()) {
            Text("Компьютер не найден. Введите его адрес вручную.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        for (computer in found) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(MaterialTheme.colorScheme.surface)
                    .clickable { selected = computer }
                    .padding(horizontal = 8.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                RadioButton(selected = selected == computer, onClick = { selected = computer })
                Column {
                    Text(computer.name.ifBlank { "Компьютер" }, fontWeight = FontWeight.Medium)
                    Text(computer.host, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 13.sp)
                }
            }
        }
        OutlinedButton(onClick = { search() }, enabled = !searching) { Text("Искать снова") }

        if (found.isEmpty()) {
            OutlinedTextField(
                value = manualHost,
                onValueChange = { manualHost = it.trim() },
                label = { Text("Адрес компьютера, например 192.168.1.2") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        OutlinedTextField(
            value = code,
            onValueChange = { value -> code = value.filter { it.isDigit() }.take(6) },
            label = { Text("Код с компьютера") },
            singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            modifier = Modifier.fillMaxWidth(),
        )
        error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        Button(
            onClick = { connect() },
            enabled = !busy && code.length == 6 && (selected != null || manualHost.isNotBlank()),
        ) {
            Text(if (busy) "Подключаем…" else "Подключить")
        }
    }
}

@Composable
private fun PairedScreen(settings: SyncSettings, onUnpair: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var lastSync by remember { mutableStateOf(settings.lastSyncAt) }
    var message by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var confirmUnpair by remember { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text("Синхронизация", fontSize = 26.sp, fontWeight = FontWeight.Bold)
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(16.dp))
                .background(MaterialTheme.colorScheme.surface)
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            InfoLine("Компьютер", listOfNotNull(settings.computerName, settings.host).joinToString(" · "))
            InfoLine("Это устройство", settings.deviceName ?: Build.MODEL)
            InfoLine("Последняя синхронизация", if (lastSync > 0) formatTime(lastSync) else "ещё не было")
        }
        Text(
            "На компьютер отправляется только время использования приложений по часам. " +
                "Синхронизация идёт сама раз в час, когда телефон подключён к Wi-Fi.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Button(enabled = !busy, onClick = {
            scope.launch {
                busy = true
                message = when (val result = Sync.run(context)) {
                    is SyncResult.Ok -> "Готово"
                    is SyncResult.Failed -> result.message
                    SyncResult.Offline -> OFFLINE_MESSAGE
                    SyncResult.Revoked -> "Компьютер отключил это устройство"
                    SyncResult.NotPaired -> null
                }
                lastSync = settings.lastSyncAt
                busy = false
                if (!settings.isPaired) onUnpair()
            }
        }) {
            Text(if (busy) "Отправляем…" else "Синхронизировать сейчас")
        }
        message?.let { Text(it, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        OutlinedButton(onClick = { confirmUnpair = true }) { Text("Отключить от компьютера") }
        Text(
            "Отключать нужно, только если этот телефон больше не должен присылать статистику. " +
                "Вне дома синхронизация просто ждёт — сопряжение при этом сохраняется.",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontSize = 13.sp,
        )
    }

    if (confirmUnpair) {
        AlertDialog(
            onDismissRequest = { confirmUnpair = false },
            title = { Text("Отключить от компьютера?") },
            text = {
                Text(
                    "Телефон перестанет отправлять статистику. Накопленные данные останутся на телефоне, " +
                        "а при повторном подключении история продолжится."
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmUnpair = false
                    onUnpair()
                }) { Text("Отключить") }
            },
            dismissButton = { TextButton(onClick = { confirmUnpair = false }) { Text("Отмена") } },
        )
    }
}

@Composable
private fun InfoLine(label: String, value: String) {
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(label, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, modifier = Modifier.weight(1f), fontWeight = FontWeight.Medium, textAlign = TextAlign.End)
    }
}

private fun parseAddress(text: String): FoundComputer {
    val host = text.substringBefore(':')
    val port = text.substringAfter(':', "").toIntOrNull() ?: SyncClient.DEFAULT_PORT
    return FoundComputer(host, port, "")
}

private fun formatTime(millis: Long): String =
    SimpleDateFormat("d MMMM, HH:mm", Locale.forLanguageTag("ru")).format(Date(millis))

private const val OFFLINE_MESSAGE =
    "Компьютер сейчас не в этой сети. Данные сохраняются на телефоне и отправятся, " +
        "когда телефон и компьютер снова будут в одной Wi-Fi сети."
