package com.tracklet.android

import android.app.AppOpsManager
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Process

data class AppUsage(val packageName: String, val label: String, val millis: Long)

class UsageReader(private val context: Context) {

    private val usageStats = context.getSystemService(UsageStatsManager::class.java)

    fun hasPermission(): Boolean {
        val appOps = context.getSystemService(AppOpsManager::class.java)
        val mode = appOps.unsafeCheckOpNoThrow(
            AppOpsManager.OPSTR_GET_USAGE_STATS, Process.myUid(), context.packageName
        )
        return mode == AppOpsManager.MODE_ALLOWED
    }

    // Время на переднем плане считаем по парам событий RESUMED -> PAUSED/STOPPED.
    // Если приложение открыто на момент end, досчитываем до end.
    fun foregroundTime(start: Long, end: Long): List<AppUsage> {
        val events = usageStats.queryEvents(start, end)
        val event = UsageEvents.Event()
        val openedAt = HashMap<String, Long>()
        val total = HashMap<String, Long>()

        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            val key = event.packageName + "/" + event.className
            when (event.eventType) {
                UsageEvents.Event.ACTIVITY_RESUMED -> openedAt[key] = event.timeStamp
                UsageEvents.Event.ACTIVITY_PAUSED, UsageEvents.Event.ACTIVITY_STOPPED -> {
                    val from = openedAt.remove(key) ?: continue
                    total.merge(event.packageName, event.timeStamp - from, Long::plus)
                }
            }
        }
        val until = minOf(end, System.currentTimeMillis())
        for ((key, from) in openedAt) {
            total.merge(key.substringBefore('/'), until - from, Long::plus)
        }

        return total
            .filter { it.value >= 1000 && it.key != context.packageName }
            .map { (pkg, millis) -> AppUsage(pkg, labelOf(pkg), millis) }
            .sortedByDescending { it.millis }
    }

    private fun labelOf(packageName: String): String {
        val pm = context.packageManager
        return try {
            pm.getApplicationInfo(packageName, 0).loadLabel(pm).toString()
        } catch (e: PackageManager.NameNotFoundException) {
            packageName
        }
    }
}
