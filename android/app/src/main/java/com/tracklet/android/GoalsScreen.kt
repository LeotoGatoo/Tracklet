package com.tracklet.android

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private val WARNING = Color(0xFFE8A33D)
private val EXCEEDED = Color(0xFFD9534F)
private val REACHED = Color(0xFF3FB68B)

@Composable
fun GoalsScreen() {
    val context = LocalContext.current
    var reloads by remember { mutableIntStateOf(0) }
    var config by remember { mutableStateOf<PhoneConfig?>(null) }
    var items by remember { mutableStateOf<List<GoalProgress>>(emptyList()) }
    var notificationsAllowed by remember { mutableStateOf(true) }
    var exactAllowed by remember { mutableStateOf(true) }

    val askNotifications = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { reloads++ }

    // при каждом возвращении на экран: свежая проверка (она же переставляет будильник) и разрешения
    LifecycleResumeEffect(Unit) {
        reloads++
        onPauseOrDispose { }
    }

    LaunchedEffect(reloads) {
        withContext(Dispatchers.IO) {
            Goals.check(context)
            config = PhoneConfig.load(context)
            items = config?.let { Goals.progress(context, it, System.currentTimeMillis()) } ?: emptyList()
        }
        notificationsAllowed = Goals.canNotify(context)
        exactAllowed = Goals.canUseExactAlarms(context)
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text("Цели и лимиты", fontSize = 28.sp, fontWeight = FontWeight.Bold)
            Text("Сегодня, с полуночи", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }

        val current = config
        if (current == null) {
            item {
                Hint(
                    "Цели для телефона задаются в Tracklet на компьютере: «Цели и лимиты» → «на телефоне». " +
                        "Телефон получит их при ближайшей синхронизации."
                )
            }
            return@LazyColumn
        }
        if (items.isEmpty()) {
            item { Hint("Для телефона пока нет целей. Их можно добавить в Tracklet на компьютере.") }
        }
        items(items, key = { it.goal.id }) { GoalCard(it) }

        item {
            Text(
                "Цели получены с компьютера " + formatReceived(current.receivedAt) + ". " +
                    "Изменения на компьютере дойдут до телефона при следующей синхронизации.",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontSize = 13.sp,
            )
        }
        if (!notificationsAllowed) {
            item {
                Permission(
                    "Уведомления выключены",
                    "Без разрешения телефон не сможет сообщить о достижении цели или лимита.",
                    "Разрешить уведомления",
                ) {
                    if (Build.VERSION.SDK_INT >= 33) {
                        askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
                    } else {
                        context.startActivity(
                            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                        )
                    }
                }
            }
        }
        item {
            if (exactAllowed) {
                Hint("Телефон проверяет цели сам и сообщит о пороге в момент, когда он будет пройден.")
            } else {
                Permission(
                    "Уведомления могут опаздывать",
                    "Без разрешения на точные будильники Android может показать уведомление с задержкой до часа. " +
                        "Разрешение не даёт приложению работать постоянно — оно лишь будит его к моменту порога.",
                    "Разрешить точное время",
                ) {
                    if (Build.VERSION.SDK_INT >= 31) {
                        context.startActivity(
                            Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:" + context.packageName))
                        )
                    }
                }
            }
        }
    }
}

private val DAY_NAMES = listOf("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")

private fun daysText(days: String): String = when (days) {
    "1234567" -> ""
    "12345" -> ", по будням"
    "67" -> ", по выходным"
    else -> ", " + days.map { DAY_NAMES[it - '1'] }.joinToString(", ")
}

@Composable
private fun GoalCard(item: GoalProgress) {
    val goal = item.goal
    val activeToday = Goals.activeOn(goal, System.currentTimeMillis())
    val color = item.category?.let { runCatching { Color(android.graphics.Color.parseColor(it.color)) }.getOrNull() }
        ?: MaterialTheme.colorScheme.primary
    val left = item.target - item.millis
    val (status, statusColor) = when {
        goal.kind == "goal" && left > 0 -> "Осталось " + formatDuration(left) to MaterialTheme.colorScheme.onSurfaceVariant
        goal.kind == "goal" -> "Цель выполнена" to REACHED
        left > 0 && item.millis < item.warnAt -> "До лимита " + formatDuration(left) to MaterialTheme.colorScheme.onSurfaceVariant
        left > 0 -> "До лимита " + formatDuration(left) to WARNING
        left == 0L -> "Лимит исчерпан" to EXCEEDED
        else -> "Превышение на " + formatDuration(-left) to EXCEEDED
    }
    val barColor = when {
        goal.kind == "goal" -> if (left <= 0) REACHED else color
        left <= 0 -> EXCEEDED
        item.millis >= item.warnAt -> WARNING
        else -> color
    }

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(MaterialTheme.colorScheme.surface)
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(10.dp).clip(CircleShape).background(color))
            Text(item.category?.name ?: "Категория", fontWeight = FontWeight.SemiBold)
            Text(
                (if (goal.kind == "goal") "не меньше " else "не больше ") + formatDuration(item.target) + daysText(goal.days),
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Box(
            Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(3.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant)
        ) {
            Box(
                Modifier.fillMaxWidth((item.millis.toFloat() / item.target).coerceIn(0f, 1f))
                    .height(6.dp).clip(RoundedCornerShape(3.dp)).background(barColor)
            )
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(formatDuration(item.millis) + " из " + formatDuration(item.target))
            val label = when {
                !goal.enabled -> "Выключено"
                !activeToday -> "Сегодня не действует"
                else -> status
            }
            Text(
                label,
                modifier = Modifier.weight(1f),
                color = if (goal.enabled && activeToday) statusColor else MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.End,
            )
        }
    }
}

@Composable
private fun Hint(text: String) {
    Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun Permission(title: String, text: String, button: String, onClick: () -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(MaterialTheme.colorScheme.surface)
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(title, fontWeight = FontWeight.SemiBold)
        Text(text, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
        OutlinedButton(onClick = onClick) { Text(button) }
    }
}

private fun formatReceived(millis: Long): String =
    SimpleDateFormat("d MMMM, HH:mm", Locale.forLanguageTag("ru")).format(Date(millis))
