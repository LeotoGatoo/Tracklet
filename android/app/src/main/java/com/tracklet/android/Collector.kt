package com.tracklet.android

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

// Переносит статистику из системы в собственную базу телефона.
// Запускается при открытии приложения, перед синхронизацией и в фоне раз в 6 часов —
// чаще, чем система успевает удалить старые события.
object Collector {

    // при первом запуске забираем всё, что система ещё помнит
    private const val FIRST_COLLECT_DAYS = 30L
    private const val WORK_NAME = "collect"

    @Synchronized
    fun collect(context: Context): Boolean {
        val reader = UsageReader(context)
        if (!reader.hasPermission()) return false

        val prefs = context.getSharedPreferences("collect", Context.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        val currentHour = now / HOUR_MS * HOUR_MS
        // текущий час ещё не закончился, поэтому в следующий раз пересчитываем его снова
        val from = prefs.getLong("next_hour", currentHour - FIRST_COLLECT_DAYS * 24 * HOUR_MS)

        val excluded = PhoneConfig.load(context)?.excluded ?: emptySet()
        val hours = reader.hourlyUsage(from, now).mapValues { (_, apps) -> apps.filter { it.packageName !in excluded } }
        UsageDatabase(context).use { it.replaceHours(hours) }
        prefs.edit().putLong("next_hour", currentHour).apply()
        return true
    }

    fun schedule(context: Context) {
        val request = PeriodicWorkRequestBuilder<CollectWorker>(6, TimeUnit.HOURS).build()
        WorkManager.getInstance(context)
            .enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
    }
}

class CollectWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        Collector.collect(applicationContext)
        return Result.success()
    }
}
