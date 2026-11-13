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
    // компьютера нет в этой сети (телефон не дома) — это не ошибка, данные дождутся следующей синхронизации
    object Offline : SyncResult()
    object NotPaired : SyncResult()
    object Revoked : SyncResult()
}

object Sync {

    // компьютер принимает не больше 40 дней за запрос, отправляем по неделе
    private const val HOURS_PER_REQUEST = 7 * 24
    private const val ICONS_PER_REQUEST = 50
    private const val WORK_NAME = "sync"

    suspend fun run(context: Context): SyncResult = withContext(Dispatchers.IO) {
        val settings = SyncSettings(context)
        val token = settings.token
        if (!settings.isPaired || token == null) return@withContext SyncResult.NotPaired
        if (!Collector.collect(context)) return@withContext SyncResult.Failed("Нет доступа к статистике")

        val now = System.currentTimeMillis()
        val currentHour = now / HOUR_MS * HOUR_MS
        val hours = UsageDatabase(context).use { db ->
            val from = if (settings.nextHour > 0) settings.nextHour else db.firstHour() ?: currentHour
            hoursFrom(db, from, now)
        }

        val missingIcons = LinkedHashSet<String>()
        try {
            for (chunk in hours.entries.chunked(HOURS_PER_REQUEST)) {
                missingIcons += sendWithRediscovery(settings, token, chunk.associate { it.key to it.value })
                // запоминаем продвижение после каждой порции, чтобы при обрыве не начинать сначала
                settings.nextHour = minOf(chunk.last().key + HOUR_MS, currentHour)
            }
        } catch (e: SyncException) {
            if (e.status == 401) {
                settings.forget()
                return@withContext SyncResult.Revoked
            }
            return@withContext SyncResult.Failed(e.message ?: "Ошибка")
        } catch (e: IOException) {
            return@withContext SyncResult.Offline
        }

        // значки не обязательны: если отправить не удалось, компьютер попросит их в следующий раз
        runCatching { sendIcons(context, settings, token, missingIcons) }
        // цели и правила с компьютера: телефон проверяет свои цели сам, в том числе вне дома
        runCatching {
            PhoneConfig.save(context, SyncClient.fetchConfig(settings.host!!, settings.port, token), now)
            // если приложение только что добавили в «не учитывать», убираем и уже записанное о нём
            PhoneConfig.load(context)?.let { config -> UsageDatabase(context).use { it.deletePackages(config.excluded) } }
            Goals.check(context)
        }

        settings.lastSyncAt = now
        // текущий час ещё не закончился, поэтому в следующий раз отправим его снова
        settings.nextHour = currentHour
        SyncResult.Ok(hours.size)
    }

    // Все часы подряд, включая пустые: пустой час тоже нужно отправить,
    // чтобы компьютер удалил устаревшие записи за него.
    private fun hoursFrom(db: UsageDatabase, from: Long, now: Long): Map<Long, List<AppUsage>> {
        val hours = sortedMapOf<Long, MutableList<AppUsage>>()
        var hour = from
        while (hour < now) {
            hours[hour] = ArrayList()
            hour += HOUR_MS
        }
        for (row in db.rows(from, now)) {
            hours[row.hourStart]?.add(AppUsage(row.packageName, row.label, row.millis))
        }
        return hours
    }

    // Адрес компьютера в сети может поменяться (роутер раздаёт адреса заново),
    // поэтому при ошибке связи ищем компьютер ещё раз и пробуем по новому адресу.
    private fun sendWithRediscovery(settings: SyncSettings, token: String, hours: Map<Long, List<AppUsage>>): List<String> {
        return try {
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

    private fun sendIcons(context: Context, settings: SyncSettings, token: String, packages: Collection<String>) {
        for (batch in packages.chunked(ICONS_PER_REQUEST)) {
            val icons = batch.mapNotNull { pkg -> AppIcons.base64Png(context, pkg)?.let { pkg to it } }.toMap()
            if (icons.isNotEmpty()) SyncClient.sendIcons(settings.host!!, settings.port, token, icons)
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
