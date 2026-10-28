package com.tracklet.android

import android.content.Context
import java.util.UUID

class SyncSettings(context: Context) {

    private val prefs = context.getSharedPreferences("sync", Context.MODE_PRIVATE)

    var host: String?
        get() = prefs.getString("host", null)
        set(value) = prefs.edit().putString("host", value).apply()

    var port: Int
        get() = prefs.getInt("port", SyncClient.DEFAULT_PORT)
        set(value) = prefs.edit().putInt("port", value).apply()

    var token: String?
        get() = prefs.getString("token", null)
        set(value) = prefs.edit().putString("token", value).apply()

    var computerName: String?
        get() = prefs.getString("computer_name", null)
        set(value) = prefs.edit().putString("computer_name", value).apply()

    var deviceName: String?
        get() = prefs.getString("device_name", null)
        set(value) = prefs.edit().putString("device_name", value).apply()

    var lastSyncAt: Long
        get() = prefs.getLong("last_sync_at", 0)
        set(value) = prefs.edit().putLong("last_sync_at", value).apply()

    // начало часа, с которого нужно отправлять в следующий раз
    var nextHour: Long
        get() = prefs.getLong("next_hour", 0)
        set(value) = prefs.edit().putLong("next_hour", value).apply()

    val isPaired: Boolean
        get() = token != null && host != null

    fun forget() {
        prefs.edit().clear().apply()
    }
}

// Постоянный идентификатор телефона для компьютера. Хранится отдельно от настроек синхронизации
// и не стирается при отключении: так повторное подключение продолжает историю этого телефона.
object DeviceId {
    fun get(context: Context): String {
        val prefs = context.getSharedPreferences("device", Context.MODE_PRIVATE)
        return prefs.getString("id", null) ?: UUID.randomUUID().toString().also {
            prefs.edit().putString("id", it).apply()
        }
    }
}
