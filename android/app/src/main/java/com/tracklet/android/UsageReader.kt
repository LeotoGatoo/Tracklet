package com.tracklet.android

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Process

const val HOUR_MS = 3_600_000L

// Сколько читать событий до начала интервала: приложение, открытое раньше start
// и ещё открытое, иначе потеряло бы время до первого события после start.
private const val LOOKBACK_MS = 6 * HOUR_MS

data class AppUsage(val packageName: String, val label: String, val millis: Long)

private data class Interval(val packageName: String, val from: Long, val to: Long)

class UsageReader(private val context: Context) {

    private val usageStats = context.getSystemService(UsageStatsManager::class.java)
    private val labels = HashMap<String, String>()

    // Время на рабочем столе система тоже записывает как приложение, но это не использование
    private val ignored = setOf(context.packageName, homePackage())

    fun hasPermission(): Boolean {
        val appOps = context.getSystemService(AppOpsManager::class.java)
        val mode = appOps.unsafeCheckOpNoThrow(
            AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName
        )
        return mode == AppOpsManager.MODE_ALLOWED
    }

    // Время по часам: ключ — начало часа. Часы без использования тоже попадают в результат
    // с пустым списком, чтобы компьютер при повторной отправке удалил устаревшие записи.
    fun hourlyUsage(start: Long, end: Long): Map<Long, List<AppUsage>> {
        val perHour = sortedMapOf<Long, HashMap<String, Long>>()
        var hour = start / HOUR_MS * HOUR_MS
        while (hour < end) {
            perHour[hour] = HashMap()
            hour += HOUR_MS
        }
        for (i in intervals(start - LOOKBACK_MS, end)) {
            var t = maxOf(i.from, start)
            while (t < i.to) {
                val hourStart = t / HOUR_MS * HOUR_MS
                val pieceEnd = minOf(i.to, hourStart + HOUR_MS)
                perHour[hourStart]?.merge(i.packageName, pieceEnd - t, Long::plus)
                t = pieceEnd
            }
        }
        return perHour.mapValues { (_, apps) ->
            apps.filter { it.value >= 1000 }.map { (pkg, millis) -> AppUsage(pkg, labelOf(pkg), millis) }
        }
    }

    // Время на переднем плане считаем по парам событий RESUMED -> PAUSED/STOPPED.
    // Если приложение открыто на момент end, досчитываем до end.
    // При выключении телефона пары может не быть: тогда закрываем отрезки моментом выключения,
    // а если телефон отключился аварийно (события выключения нет) — последним событием перед включением.
    private fun intervals(start: Long, end: Long): List<Interval> {
        val events = usageStats.queryEvents(start, end)
        val event = UsageEvents.Event()
        val openedAt = HashMap<String, Long>()
        val result = ArrayList<Interval>()
        var lastEventAt = start

        fun closeAll(at: Long) {
            for ((key, from) in openedAt) {
                if (at > from) result += Interval(key.substringBefore('/'), from, at)
            }
            openedAt.clear()
        }

        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            when (event.eventType) {
                UsageEvents.Event.DEVICE_SHUTDOWN -> closeAll(event.timeStamp)
                UsageEvents.Event.DEVICE_STARTUP -> closeAll(lastEventAt)
            }
            lastEventAt = event.timeStamp
            if (event.packageName in ignored) continue
            val key = event.packageName + "/" + event.className
            when (event.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED -> openedAt[key] = event.timeStamp
                UsageEvents.Event.ACTIVITY_PAUSED, UsageEvents.Event.ACTIVITY_STOPPED -> {
                    val from = openedAt.remove(key) ?: continue
                    result += Interval(event.packageName, from, event.timeStamp)
                }
            }
        }
        val until = minOf(end, System.currentTimeMillis())
        for ((key, from) in openedAt) {
            result += Interval(key.substringBefore('/'), from, until)
        }
        return result
    }

    private fun homePackage(): String? {
        val intent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        return context.packageManager.resolveActivity(intent, PackageManager.MATCH_DEFAULT_ONLY)
            ?.activityInfo?.packageName
    }

    private fun labelOf(packageName: String): String = labels.getOrPut(packageName) {
        val pm = context.packageManager
        try {
            pm.getApplicationInfo(packageName, 0).loadLabel(pm).toString()
        } catch (e: PackageManager.NameNotFoundException) {
            packageName
        }
    }
}
