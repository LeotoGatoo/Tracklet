package com.tracklet.android

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.IOException
import java.util.concurrent.TimeUnit

sealed class SyncResult {
    data class Ok(val hours: Int) : SyncResult()
    data class Failed(val message: String) : SyncResult()
    object NotPaired : SyncResult()
    object Revoked : SyncResult()
}

object Sync {

    // системная статистика хранится около недели, раньше смысла отправлять нет
    private const val FIRST_SYNC_DAYS = 7L
    private const val WORK_NAME = "sync"

    suspend fun run(context: Context): SyncResult = withContext(Dispatchers.IO) {
        val settings = SyncSettings(context)
        val token = settings.token
        if (!settings.isPaired || token == null) return@withContext SyncResult.NotPaired

        val reader = UsageReader(context)
        if (!reader.hasPermission()) return@withContext SyncResult.Failed("Нет доступа к статистике")

        val now = System.currentTimeMillis()
        val from = maxOf(settings.nextHour, now - FIRST_SYNC_DAYS * 24 * HOUR_MS)
        val hours = reader.hourlyUsage(from, now)

        try {
            sendWithRediscovery(settings, token, hours)
        } catch (e: SyncException) {
            if (e.status == 401) {
                settings.forget()
                return@withContext SyncResult.Revoked
            }
            return@withContext SyncResult.Failed(e.message ?: "Ошибка")
        } catch (e: IOException) {
            return@withContext SyncResult.Failed("Компьютер не найден в сети")
        }

        settings.lastSyncAt = now
        // текущий час ещё не закончился, поэтому в следующий раз отправим его снова
        settings.nextHour = now / HOUR_MS * HOUR_MS
        SyncResult.Ok(hours.size)
    }

    // Адрес компьютера в сети может поменяться (роутер раздаёт адреса заново),
    // поэтому при ошибке связи ищем компьютер ещё раз и пробуем по новому адресу.
    private fun sendWithRediscovery(settings: SyncSettings, token: String, hours: Map<Long, List<AppUsage>>) {
        try {
            SyncClient.sendUsage(settings.host!!, settings.port, token, hours)
        } catch (e: SyncException) {
            throw e
        } catch (e: IOException) {
            val found = SyncClient.discover()
            val computer = found.firstOrNull { it.name == settings.computerName } ?: found.singleOrNull() ?: throw e
            settings.host = computer.host
            settings.port = computer.port
            SyncClient.sendUsage(computer.host, computer.port, token, hours)
        }
    }

    fun schedule(context: Context) {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.UNMETERED)
            .build()
        val request = PeriodicWorkRequestBuilder<SyncWorker>(1, TimeUnit.HOURS)
            .setConstraints(constraints)
            .build()
        WorkManager.getInstance(context)
            .enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
    }

    fun cancel(context: Context) {
        WorkManager.getInstance(context).cancelUniqueWork(WORK_NAME)
    }
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = when (Sync.run(applicationContext)) {
        is SyncResult.Failed -> Result.retry()
        SyncResult.Revoked -> {
            Sync.cancel(applicationContext)
            Result.success()
        }
        else -> Result.success()
    }
}
