package com.tradebot0.android.platform

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.FileProvider
import java.io.File

object ExportManager {
    fun copyFileToUri(context: Context, source: File, destUri: Uri): Boolean {
        if (!source.isFile) return false
        return try {
            context.contentResolver.openOutputStream(destUri)?.use { out ->
                source.inputStream().use { input ->
                    input.copyTo(out)
                }
            } ?: return false
            true
        } catch (_: Exception) {
            false
        }
    }

    fun shareFile(
        activity: Activity,
        file: File,
        mimeType: String,
        chooserTitle: String,
    ): Boolean {
        if (!file.isFile) return false
        return try {
            val authority = "${activity.packageName}.fileprovider"
            val contentUri = FileProvider.getUriForFile(activity, authority, file)
            val sendIntent = Intent(Intent.ACTION_SEND).apply {
                type = mimeType
                putExtra(Intent.EXTRA_STREAM, contentUri)
                clipData = ClipData.newRawUri("", contentUri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            val chooser = Intent.createChooser(sendIntent, chooserTitle).apply {
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            activity.startActivity(chooser)
            true
        } catch (_: ActivityNotFoundException) {
            false
        } catch (_: Exception) {
            false
        }
    }

    fun pruneOldExports(context: Context, maxAgeMs: Long = 24L * 60L * 60L * 1000L) {
        val cutoff = System.currentTimeMillis() - maxAgeMs
        listOf(File(context.filesDir, "exports"), File(context.cacheDir, "exports")).forEach { dir ->
            if (!dir.isDirectory) return@forEach
            dir.listFiles()?.forEach { child ->
                if (child.isFile && (maxAgeMs <= 0L || child.lastModified() <= cutoff)) {
                    runCatching { child.delete() }
                }
            }
        }
    }
}
