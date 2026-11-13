package com.tracklet.android

import android.content.Context
import org.json.JSONObject
import java.io.File

data class Category(val id: Long, val name: String, val color: String)

data class PhoneGoal(
    val id: Long,
    val kind: String,
    val categoryId: Long,
    val minutes: Int,
    val warnPercent: Int,
    val enabled: Boolean,
    // дни недели, когда цель действует: "12345" — по будням, 1 — понедельник
    val days: String,
)

// Категории, правила для приложений и цели для телефона, полученные с компьютера при синхронизации.
// Хранятся в файле, поэтому проверка целей работает и вне дома, без связи с компьютером.
data class PhoneConfig(
    val categories: Map<Long, Category>,
    val rules: Map<String, Long>,
    val goals: List<PhoneGoal>,
    // приложения из списка «не учитывать»: телефон их не записывает и не отправляет
    val excluded: Set<String>,
    val receivedAt: Long,
) {
    companion object {
        private const val FILE = "config.json"

        fun save(context: Context, json: String, now: Long) {
            val wrapped = JSONObject().put("received_at", now).put("config", JSONObject(json))
            File(context.filesDir, FILE).writeText(wrapped.toString())
        }

        fun load(context: Context): PhoneConfig? {
            val file = File(context.filesDir, FILE)
            if (!file.exists()) return null
            val wrapped = runCatching { JSONObject(file.readText()) }.getOrNull() ?: return null
            val json = wrapped.getJSONObject("config")

            val categories = HashMap<Long, Category>()
            val categoryList = json.getJSONArray("categories")
            for (i in 0 until categoryList.length()) {
                val c = categoryList.getJSONObject(i)
                categories[c.getLong("id")] = Category(c.getLong("id"), c.getString("name"), c.getString("color"))
            }
            val rules = HashMap<String, Long>()
            val ruleObject = json.getJSONObject("rules")
            for (pkg in ruleObject.keys()) rules[pkg] = ruleObject.getLong(pkg)

            val goals = ArrayList<PhoneGoal>()
            val goalList = json.getJSONArray("goals")
            for (i in 0 until goalList.length()) {
                val g = goalList.getJSONObject(i)
                goals += PhoneGoal(
                    g.getLong("id"), g.getString("kind"), g.getLong("category_id"),
                    g.getInt("minutes"), g.getInt("warn_percent"), g.getBoolean("enabled"),
                    g.optString("days", "1234567"),
                )
            }
            val excluded = HashSet<String>()
            val excludedList = json.optJSONArray("excluded")
            if (excludedList != null) for (i in 0 until excludedList.length()) excluded += excludedList.getString(i)
            return PhoneConfig(categories, rules, goals, excluded, wrapped.getLong("received_at"))
        }
    }
}
