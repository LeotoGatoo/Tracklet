package com.tracklet.android

import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.util.Base64
import androidx.core.graphics.drawable.toBitmap
import java.io.ByteArrayOutputStream

object AppIcons {

    fun bitmap(context: Context, packageName: String, size: Int): Bitmap? = try {
        context.packageManager.getApplicationIcon(packageName).toBitmap(size, size)
    } catch (e: PackageManager.NameNotFoundException) {
        null
    }

    // значок для компьютера: PNG в base64, компьютер всё равно перерисует его в 64×64
    fun base64Png(context: Context, packageName: String): String? {
        val icon = bitmap(context, packageName, 96) ?: return null
        val out = ByteArrayOutputStream()
        icon.compress(Bitmap.CompressFormat.PNG, 100, out)
        return Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
    }
}
