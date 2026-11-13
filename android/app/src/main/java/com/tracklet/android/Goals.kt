package com.tracklet.android

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

data class GoalProgress(val goal: PhoneGoal, val category: Category?, val millis: Long) {
    val target: Long get() = goal.minutes * 60_000L
    val warnAt: Long get() = target * goal.warnPercent / 100

    // события, пороги которых уже пройдены
    val dueEvents: List<String>
        get() = when {
            goal.kind == "goal" -> if (millis >= target) listOf("reached") else emptyList()
            else -> listOfNotNull(if (millis >= warnAt) "warning" else null, if (millis >= target) "exceeded" else null)
        }
}

// Цели и лимиты для телефона: телефон проверяет их сам, по своей статистике, без связи с компьютером.
object Goals {

    private const val CHANNEL = "goals"
    private const val WORK_NAME = "goals"
    private const val MIN_ALARM_DELAY = 60_000L

    // день недели как на компьютере: 1 — понедельник, 7 — воскресенье
    fun isoWeekday(time: Long): Char {
        val day = Calendar.getInstance().apply { timeInMillis = time }.get(Calendar.DAY_OF_WEEK)
        return '0' + ((day + 5) % 7 + 1)
    }

    fun activeOn(goal: PhoneGoal, time: Long): Boolean = isoWeekday(time) in goal.days

    fun dayStart(now: Long): Long = Calendar.getInstance().apply {
        timeInMillis = now
        set(Calendar.HOUR_OF_DAY, 0)
        set(Calendar.MINUTE, 0)
        set(Calendar.SECOND, 0)
        set(Calendar.MILLISECOND, 0)
    }.timeInMillis

    // Время по категориям с полуночи по местному времени. Открытое сейчас приложение
    // считается до текущего момента; при выключенном экране время не идёт.
    fun progress(context: Context, config: PhoneConfig, now: Long): List<GoalProgress> {
        val reader = UsageReader(context)
        if (!reader.hasPermission()) return emptyList()
        val perCategory = HashMap<Long, Long>()
        for (apps in reader.hourlyUsage(dayStart(now), now).values) {
            for (app in apps) {
                val category = config.rules[app.packageName] ?: continue
                perCategory.merge(category, app.millis, Long::plus)
            }
        }
        return config.goals.map { GoalProgress(it, config.categories[it.categoryId], perCategory[it.categoryId] ?: 0L) }
    }

    @Synchronized
    fun check(context: Context) {
        val config = PhoneConfig.load(context) ?: return
        val now = System.currentTimeMillis()
        val items = progress(context, config, now).filter { it.goal.enabled }
        notifyNew(context, items.filter { activeOn(it.goal, now) }, now)
        scheduleNextCheck(context, items, now)
    }

    // Каждое уведомление — один раз за день. В отметку входит и порог: если цель изменили
    // на компьютере, уведомление по новым условиям придёт снова (так же, как на компьютере).
    private fun notifyNew(context: Context, items: List<GoalProgress>, now: Long) {
        // без разрешения на уведомления отметки не ставим: после разрешения уведомление ещё придёт
        if (!canNotify(context)) return
        val prefs = context.getSharedPreferences("goal_notifications", Context.MODE_PRIVATE)
        val day = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date(now))
        val sent = prefs.getStringSet("sent", emptySet())!!.filter { it.startsWith(day) }.toMutableSet()

        for (item in items) {
            val key = "$day|${item.goal.id}|${item.goal.kind}|${item.goal.minutes}|${item.goal.warnPercent}"
            val new = item.dueEvents.filter { sent.add("$key|$it") }
            // если предупреждение и превышение пройдены одновременно, показываем только превышение
            val event = listOf("exceeded", "warning", "reached").firstOrNull { it in new } ?: continue
            show(context, item, event)
        }
        prefs.edit().putStringSet("sent", sent).apply()
    }

    private fun show(context: Context, item: GoalProgress, event: String) {
        val name = item.category?.name ?: "Категория"
        val done = formatDuration(item.millis)
        val target = formatDuration(item.target)
        val (title, text) = when (event) {
            "reached" -> "Цель выполнена" to "$name: $done сегодня, цель — $target"
            "exceeded" -> "Лимит исчерпан" to "$name: $done сегодня при лимите $target"
            else -> "Лимит почти исчерпан" to "$name: $done из $target"
        }

        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, "Цели и лимиты", NotificationManager.IMPORTANCE_DEFAULT)
        )
        val open = PendingIntent.getActivity(
            context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(text)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        // одно уведомление на цель: «лимит исчерпан» заменяет «почти исчерпан», а не встаёт рядом
        NotificationManagerCompat.from(context).notify(item.goal.id.toInt(), notification)
    }

    fun canNotify(context: Context): Boolean {
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) return false
        return NotificationManagerCompat.from(context).areNotificationsEnabled()
    }

    fun canUseExactAlarms(context: Context): Boolean =
        Build.VERSION.SDK_INT < 31 || context.getSystemService(AlarmManager::class.java).canScheduleExactAlarms()

    // Время копится, только пока телефоном пользуются, поэтому ближайший порог не может быть
    // пройден раньше, чем через «сколько осталось». На этот момент и ставится проверка. Если человек
    // отвлёкся и порог не пройден, проверка просто переставится на новый прогноз.
    // Если все пороги на сегодня уже пройдены, следующий возможный — в новом дне,
    // не раньше чем через «полночь + самый ранний порог».
    private fun scheduleNextCheck(context: Context, items: List<GoalProgress>, now: Long) {
        val tomorrow = Calendar.getInstance().apply {
            timeInMillis = dayStart(now)
            add(Calendar.DAY_OF_MONTH, 1)
        }.timeInMillis
        val remaining = items.mapNotNull { item ->
            val thresholds = if (item.goal.kind == "goal") listOf(item.target) else listOf(item.warnAt, item.target)
            val today = if (activeOn(item.goal, now)) thresholds.filter { it > item.millis }.minOrNull()?.minus(item.millis) else null
            today ?: if (activeOn(item.goal, tomorrow)) tomorrow - now + thresholds.min() else null
        }.minOrNull()

        val alarms = context.getSystemService(AlarmManager::class.java)
        val intent = PendingIntent.getBroadcast(
            context, 0, Intent(context, GoalAlarmReceiver::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        if (remaining == null) {
            alarms.cancel(intent)
            return
        }
        val at = now + maxOf(remaining, MIN_ALARM_DELAY)
        // точный будильник — только если пользователь разрешил; иначе Android может сдвинуть его до часа
        if (canUseExactAlarms(context)) {
            alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, intent)
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, intent)
        }
    }

    // Страховочная проверка раз в 15 минут — чаще WorkManager не позволяет. Она же восстанавливает
    // будильник после перезагрузки телефона: задачи WorkManager перезагрузку переживают, будильники — нет.
    fun schedule(context: Context) {
        val request = PeriodicWorkRequestBuilder<GoalWorker>(15, TimeUnit.MINUTES).build()
        WorkManager.getInstance(context)
            .enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
    }
}

class GoalWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        Goals.check(applicationContext)
        return Result.success()
    }
}

// Будильники сбрасываются при перезагрузке, а точные — ещё и при смене разрешения на них.
// В обоих случаях сразу проверяем цели заново: проверка сама поставит нужный будильник.
class GoalRescheduleReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        thread {
            try {
                Goals.check(context.applicationContext)
            } finally {
                pending.finish()
            }
        }
    }
}

class GoalAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val pending = goAsync()
        thread {
            try {
                Goals.check(context.applicationContext)
            } finally {
                pending.finish()
            }
        }
    }
}
