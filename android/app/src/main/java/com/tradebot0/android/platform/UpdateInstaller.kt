package com.tradebot0.android.platform

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import com.tradebot0.android.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.Locale

data class UpdateInstallResult(
    val ok: Boolean,
    val message: String,
)

object UpdateInstaller {
    private val SHA256_REGEX = Regex("^[0-9a-fA-F]{64}$")
    private const val MAX_APK_BYTES = 200L * 1024L * 1024L
    private val installMutex = Mutex()

    suspend fun downloadAndInstall(
        activity: Activity,
        url: String,
        expectedSha256: String,
    ): UpdateInstallResult {
        if (!BuildConfig.ALLOW_SELF_UPDATE_INSTALL) {
            return UpdateInstallResult(false, "In-app APK install is disabled in this distribution flavor.")
        }
        val cleanUrl = url.trim()
        if (!cleanUrl.startsWith("https://", ignoreCase = true)) {
            return UpdateInstallResult(false, "Only HTTPS update downloads are permitted.")
        }
        if (!installMutex.tryLock()) {
            return UpdateInstallResult(false, "An update download is already in progress.")
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                !activity.packageManager.canRequestPackageInstalls()
            ) {
                val permIntent = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${activity.packageName}"),
                )
                activity.runOnUiThread {
                    runCatching { activity.startActivity(permIntent) }
                }
                return UpdateInstallResult(
                    false,
                    "Please enable 'Install unknown apps' for TradeBot0, then tap Download & Install again.",
                )
            }

            val apkFile = File(File(activity.cacheDir, "updates"), "TradeBot0-update.apk")

            val downloadResult = withContext(Dispatchers.IO) {
                apkFile.parentFile?.mkdirs()
                var conn: HttpURLConnection? = null
                try {
                    conn = (URL(cleanUrl).openConnection() as HttpURLConnection).apply {
                        connectTimeout = 15_000
                        readTimeout = 60_000
                        instanceFollowRedirects = true
                    }
                    val code = conn.responseCode
                    if (code !in 200..299) {
                        return@withContext UpdateInstallResult(false, "Download failed (HTTP $code).")
                    }
                    val finalUrl = conn.url?.toString().orEmpty()
                    if (!finalUrl.startsWith("https://", ignoreCase = true)) {
                        return@withContext UpdateInstallResult(false, "Rejected non-HTTPS redirect.")
                    }

                    val digest = MessageDigest.getInstance("SHA-256")
                    var totalBytes = 0L
                    conn.inputStream.use { input ->
                        apkFile.outputStream().use { out ->
                            val buf = ByteArray(65536)
                            while (true) {
                                val n = input.read(buf)
                                if (n <= 0) break
                                totalBytes += n
                                if (totalBytes > MAX_APK_BYTES) {
                                    throw IllegalStateException("APK exceeds maximum permitted size (200 MB).")
                                }
                                digest.update(buf, 0, n)
                                out.write(buf, 0, n)
                            }
                        }
                    }

                    val actualSha = digest.digest().joinToString("") { "%02x".format(it) }
                    val exp = expectedSha256.trim().lowercase(Locale.US)
                    if (!SHA256_REGEX.matches(exp) || actualSha != exp) {
                        apkFile.delete()
                        return@withContext UpdateInstallResult(false, "APK SHA-256 checksum missing or verification failed.")
                    }
                    UpdateInstallResult(true, "Verified SHA-256. Opening Android installer...")
                } catch (exc: Exception) {
                    apkFile.delete()
                    UpdateInstallResult(false, "Download error: ${exc.message ?: exc.javaClass.simpleName}")
                } finally {
                    conn?.disconnect()
                }
            }

            if (!downloadResult.ok) return downloadResult

            return withContext(Dispatchers.Main) {
                try {
                    val authority = "${activity.packageName}.fileprovider"
                    val contentUri = FileProvider.getUriForFile(activity, authority, apkFile)
                    val installIntent = Intent(Intent.ACTION_VIEW).apply {
                        setDataAndType(contentUri, "application/vnd.android.package-archive")
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    activity.startActivity(installIntent)
                    UpdateInstallResult(true, "Installer launched.")
                } catch (exc: Exception) {
                    UpdateInstallResult(false, "Could not launch installer: ${exc.message}")
                }
            }
        } finally {
            installMutex.unlock()
        }
    }

    fun cleanupCachedUpdates(context: android.content.Context) {
        val updatesDir = File(context.cacheDir, "updates")
        if (!updatesDir.isDirectory) return
        updatesDir.listFiles()?.forEach { f ->
            if (f.isFile && f.name.endsWith(".apk", ignoreCase = true)) {
                runCatching { f.delete() }
            }
        }
    }
}
