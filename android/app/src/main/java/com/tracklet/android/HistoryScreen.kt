package com.tracklet.android

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

enum class Period(val label: String) { DAY("День"), WEEK("Неделя"), MONTH("Месяц") }

// Начала дней периода (для дня — одно); конец периода — последний элемент.
data class PeriodRange(val dayStarts: List<Long>) {
    val start get() = dayStarts.first()
    val end get() = dayStarts.last()
}

// offset — на сколько периодов назад от текущего (0 — текущий), как в веб-интерфейсе
fun periodRange(period: Period, offset: Int): PeriodRange {
    val cal = Calendar.getInstance().apply {
        set(Calendar.HOUR_OF_DAY, 0)
        set(Calendar.MINUTE, 0)
        set(Calendar.SECOND, 0)
        set(Calendar.MILLISECOND, 0)
    }
    val days = when (period) {
        Period.DAY -> {
            cal.add(Calendar.DAY_OF_MONTH, offset)
            1
        }
        Period.WEEK -> {
            // неделя с понедельника
            val sinceMonday = (cal.get(Calendar.DAY_OF_WEEK) + 5) % 7
            cal.add(Calendar.DAY_OF_MONTH, -sinceMonday + offset * 7)
            7
        }
        Period.MONTH -> {
            cal.set(Calendar.DAY_OF_MONTH, 1)
            cal.add(Calendar.MONTH, offset)
            cal.getActualMaximum(Calendar.DAY_OF_MONTH)
        }
    }
    val starts = ArrayList<Long>()
    repeat(days + 1) {
        starts += cal.timeInMillis
        cal.add(Calendar.DAY_OF_MONTH, 1)
    }
    return PeriodRange(starts)
}

private data class History(val apps: List<AppUsage>, val bars: List<Long>, val total: Long)

private fun buildHistory(rows: List<HourRow>, period: Period, range: PeriodRange): History {
    val perApp = LinkedHashMap<String, AppUsage>()
    val bars = LongArray(if (period == Period.DAY) 24 else range.dayStarts.size - 1)
    for (row in rows) {
        val old = perApp[row.packageName]
        perApp[row.packageName] = AppUsage(row.packageName, row.label, (old?.millis ?: 0) + row.millis)
        val index = if (period == Period.DAY) {
            ((row.hourStart - range.start) / HOUR_MS).toInt()
        } else {
            range.dayStarts.indexOfLast { it <= row.hourStart }
        }
        if (index in bars.indices) bars[index] += row.millis
    }
    val apps = perApp.values.filter { it.millis >= 60_000 }.sortedByDescending { it.millis }
    return History(apps, bars.toList(), bars.sum())
}

private val ruLocale = Locale.forLanguageTag("ru")

private fun formatDate(millis: Long, pattern: String) = SimpleDateFormat(pattern, ruLocale).format(Date(millis))

private fun periodTitle(period: Period, offset: Int, range: PeriodRange): String = when {
    offset == 0 -> when (period) {
        Period.DAY -> "Сегодня"
        Period.WEEK -> "Эта неделя"
        Period.MONTH -> "Этот месяц"
    }
    period == Period.DAY && offset == -1 -> "Вчера"
    period == Period.DAY -> formatDate(range.start, "d MMMM")
    period == Period.WEEK -> "Неделя"
    else -> formatDate(range.start, "LLLL yyyy").replaceFirstChar { it.uppercase() }
}

private fun periodSubtitle(period: Period, range: PeriodRange): String {
    val last = range.end - 1
    return if (period == Period.DAY) {
        formatDate(last, "EEEE, d MMMM yyyy")
    } else {
        formatDate(range.start, "d MMMM") + " — " + formatDate(last, "d MMMM yyyy")
    }
}

@Composable
fun HistoryScreen() {
    val context = LocalContext.current
    var period by remember { mutableStateOf(Period.DAY) }
    var offset by remember { mutableIntStateOf(0) }
    var reloads by remember { mutableIntStateOf(0) }
    var history by remember { mutableStateOf<History?>(null) }
    val range = remember(period, offset) { periodRange(period, offset) }

    // при возвращении в приложение подтягиваем свежую статистику
    LifecycleResumeEffect(Unit) {
        reloads++
        onPauseOrDispose { }
    }

    LaunchedEffect(range, reloads) {
        history = withContext(Dispatchers.IO) {
            Collector.collect(context)
            val rows = UsageDatabase(context).use { it.rows(range.start, range.end) }
            buildHistory(rows, period, range)
        }
    }

    val data = history
    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(20.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text(periodTitle(period, offset, range), fontSize = 28.sp, fontWeight = FontWeight.Bold)
            Text(periodSubtitle(period, range), color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(12.dp))
            PeriodControls(
                period = period,
                canGoForward = offset < 0,
                onPeriod = {
                    period = it
                    offset = 0
                },
                onBack = { offset-- },
                onForward = { if (offset < 0) offset++ },
            )
        }
        if (data != null) {
            item { BarsCard(data, period, range) }
            if (data.apps.isEmpty()) {
                item { Text("Нет данных за этот период", color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            val top = data.apps.firstOrNull()?.millis ?: 1L
            items(data.apps, key = { it.packageName }) { app ->
                UsageRow(app, app.millis.toFloat() / top)
            }
        }
    }
}

@Composable
private fun PeriodControls(
    period: Period,
    canGoForward: Boolean,
    onPeriod: (Period) -> Unit,
    onBack: () -> Unit,
    onForward: () -> Unit,
) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = onBack, contentPadding = PaddingValues(0.dp), modifier = Modifier.size(44.dp)) {
            Text("‹", fontSize = 22.sp)
        }
        OutlinedButton(
            onClick = onForward,
            enabled = canGoForward,
            contentPadding = PaddingValues(0.dp),
            modifier = Modifier.size(44.dp),
        ) {
            Text("›", fontSize = 22.sp)
        }
        Row(
            modifier = Modifier
                .weight(1f)
                .clip(RoundedCornerShape(12.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant)
                .padding(4.dp),
        ) {
            for (p in Period.entries) {
                val selected = p == period
                TextButton(
                    onClick = { onPeriod(p) },
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(8.dp))
                        .background(if (selected) MaterialTheme.colorScheme.surface else Color.Transparent),
                    contentPadding = PaddingValues(vertical = 6.dp),
                ) {
                    Text(
                        p.label,
                        fontSize = 13.sp,
                        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                        color = if (selected) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun BarsCard(data: History, period: Period, range: PeriodRange) {
    val max = data.bars.maxOrNull()?.takeIf { it > 0 } ?: 1L
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(MaterialTheme.colorScheme.surface)
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text("Всего: " + formatDuration(data.total), fontWeight = FontWeight.SemiBold)
        Row(
            modifier = Modifier.fillMaxWidth().height(110.dp),
            horizontalArrangement = Arrangement.spacedBy(3.dp),
            verticalAlignment = Alignment.Bottom,
        ) {
            for (value in data.bars) {
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight(if (value > 0) maxOf(0.02f, value.toFloat() / max) else 0f)
                        .clip(RoundedCornerShape(topStart = 4.dp, topEnd = 4.dp))
                        .background(MaterialTheme.colorScheme.primary)
                )
            }
        }
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            val labels = if (period == Period.DAY) {
                listOf("0", "6", "12", "18", "24")
            } else {
                listOf(formatDate(range.start, "d MMM"), formatDate(range.end - 1, "d MMM"))
            }
            for (label in labels) {
                Text(label, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}
