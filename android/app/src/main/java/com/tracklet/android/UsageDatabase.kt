package com.tracklet.android

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

data class HourRow(val hourStart: Long, val packageName: String, val label: String, val millis: Long)

// Своя история на телефоне: система хранит подробные события использования около недели,
// а для месяца и листания назад нужны данные за больший срок.
class UsageDatabase(context: Context) : SQLiteOpenHelper(context, "usage.db", null, 1) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            "CREATE TABLE hourly_usage (" +
                " hour_start INTEGER NOT NULL," +
                " package TEXT NOT NULL," +
                " label TEXT NOT NULL," +
                " millis INTEGER NOT NULL," +
                " PRIMARY KEY (hour_start, package))"
        )
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {}

    // Каждый присланный час заменяется целиком, как и на компьютере.
    fun replaceHours(hours: Map<Long, List<AppUsage>>) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            for ((hourStart, apps) in hours) {
                db.delete("hourly_usage", "hour_start = ?", arrayOf(hourStart.toString()))
                for (app in apps) {
                    val values = ContentValues().apply {
                        put("hour_start", hourStart)
                        put("package", app.packageName)
                        put("label", app.label)
                        put("millis", app.millis)
                    }
                    db.insert("hourly_usage", null, values)
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
    }

    fun deletePackages(packages: Collection<String>) {
        for (pkg in packages) writableDatabase.delete("hourly_usage", "package = ?", arrayOf(pkg))
    }

    fun rows(start: Long, end: Long): List<HourRow> {
        val result = ArrayList<HourRow>()
        readableDatabase.rawQuery(
            "SELECT hour_start, package, label, millis FROM hourly_usage" +
                " WHERE hour_start >= ? AND hour_start < ? ORDER BY hour_start",
            arrayOf(start.toString(), end.toString()),
        ).use { c ->
            while (c.moveToNext()) {
                result += HourRow(c.getLong(0), c.getString(1), c.getString(2), c.getLong(3))
            }
        }
        return result
    }

    fun firstHour(): Long? = readableDatabase.rawQuery("SELECT MIN(hour_start) FROM hourly_usage", null).use { c ->
        if (c.moveToFirst() && !c.isNull(0)) c.getLong(0) else null
    }
}
