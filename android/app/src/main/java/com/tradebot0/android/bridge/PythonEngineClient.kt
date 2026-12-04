package com.tradebot0.android.bridge

import android.content.Intent
import android.net.Uri
import com.chaquo.python.Python
import com.tradebot0.android.MainActivity
import com.tradebot0.android.platform.ExportManager
import com.tradebot0.android.platform.UpdateInstaller
import com.tradebot0.android.security.ApiKeyVault
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.lang.ref.WeakReference

@OptIn(ExperimentalCoroutinesApi::class)
class PythonEngineClient(
    private val keyVault: ApiKeyVault,
) {
    private val fastDispatcher: CoroutineDispatcher = Dispatchers.IO.limitedParallelism(2)
    private val longDispatcher: CoroutineDispatcher = Dispatchers.IO.limitedParallelism(4)

    val initReady = CompletableDeferred<Unit>()

    @Volatile
    private var activityRef: WeakReference<MainActivity>? = null

    fun attachActivity(activity: MainActivity?) {
        activityRef = activity?.let { WeakReference(it) }
    }

    companion object {
        private val ALLOWED_EXTERNAL_URLS = setOf(
            "https://aistudio.google.com/apikey",
            "https://github.com/will095614/TradeBot0",
            "https://github.com/will095614/TradeBot0/issues",
            "https://github.com/will095614/TradeBot0/blob/master/PRIVACY.md",
            "https://github.com/will095614/TradeBot0/blob/master/TERMS.md",
        )
        private val LONG_METHODS = setOf(
            "get_event_article",
            "save_and_launch",
            "continue_without_key",
            "test_api_key",
            "reset_arena",
            "delete_all_local_data",
            "check_for_updates",
            "export_trade_journal",
            "shutdown",
        )
    }

    suspend fun callBridge(method: String, args: JSONArray): Any? {
        initReady.await()

        when (method) {
            "toggle_fullscreen" -> return false
            "open_external_url" -> {
                val url = args.optString(0, "")
                if (url !in ALLOWED_EXTERNAL_URLS) {
                    return JSONObject().put("status", "error").put("message", "URL not allowed")
                }
                val activity = activityRef?.get()
                    ?: return JSONObject().put("status", "error").put("message", "Activity unavailable")
                return withContext(Dispatchers.Main) {
                    try {
                        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                            addCategory(Intent.CATEGORY_BROWSABLE)
                        }
                        activity.startActivity(intent)
                        JSONObject().put("status", "ok").put("url", url)
                    } catch (exc: Exception) {
                        JSONObject().put("status", "error").put("message", exc.message ?: "No browser available")
                    }
                }
            }
        }

        // Intercept API key before calling Python save_and_launch so plaintext never crosses call_bridge_json
        var forwardedArgs = args
        if (method == "save_and_launch") {
            val first = args.opt(0)
            var rawKey = ""
            if (first is JSONObject) {
                rawKey = first.optString("gemini", "")
            } else if (first is String) {
                rawKey = first
            }
            if (rawKey.isNotBlank()) {
                if (!rawKey.all { it.code in 0..127 }) {
                    return JSONObject()
                        .put("status", "error")
                        .put("ok", false)
                        .put("message", "API key must contain ASCII characters only.")
                        .put("ai_online", false)
                }
                val savedOk = keyVault.saveApiKey(rawKey)
                if (!savedOk) {
                    return JSONObject()
                        .put("status", "error")
                        .put("ok", false)
                        .put("message", "Failed to encrypt and save Gemini API key in Keystore.")
                        .put("ai_online", false)
                }
                withContext(longDispatcher) {
                    Python.getInstance()
                        .getModule("src.android_runtime")
                        .callAttr("set_runtime_api_key", rawKey)
                }
                val sanitizedArgs = JSONArray()
                for (i in 0 until args.length()) {
                    val item = args.opt(i)
                    if (i == 0 && item is JSONObject) {
                        val copy = JSONObject(item.toString())
                        copy.put("gemini", "")
                        sanitizedArgs.put(copy)
                    } else if (i == 0 && item is String) {
                        sanitizedArgs.put("")
                    } else {
                        sanitizedArgs.put(item)
                    }
                }
                forwardedArgs = sanitizedArgs
            }
        }

        if (method == "continue_without_key") {
            keyVault.saveApiKey("")
            withContext(longDispatcher) {
                Python.getInstance()
                    .getModule("src.android_runtime")
                    .callAttr("set_runtime_api_key", "")
            }
        }

        val dispatcher = if (method in LONG_METHODS) longDispatcher else fastDispatcher
        val envelope = withContext(dispatcher) {
            val rawEnvelope = Python.getInstance()
                .getModule("src.android_runtime")
                .callAttr("call_bridge_json", method, forwardedArgs.toString())
                .toString()
            JSONObject(rawEnvelope)
        }
        if (!envelope.optBoolean("ok", false)) {
            throw IllegalStateException(envelope.optString("error", "Bridge call failed"))
        }
        val data = envelope.opt("data")

        if (method == "export_trade_journal" && data is JSONObject && data.optBoolean("ok", false)) {
            val path = data.optString("path", "")
            val fmt = data.optString("format", "csv")
            val activity = activityRef?.get()
            if (path.isNotBlank() && activity != null) {
                val srcFile = File(path)
                val mime = if (fmt == "json") "application/json" else "text/csv"
                val saved = activity.saveExportViaPicker(srcFile, mime)
                if (!saved) {
                    return JSONObject().put("ok", false).put("cancelled", true)
                }
            }
        }

        if (method == "shutdown") {
            activityRef?.get()?.let { act ->
                withContext(Dispatchers.Main) {
                    act.finishAndRemoveTask()
                }
            }
        }

        return data
    }

    suspend fun exportDebugLogs(): JSONObject {
        initReady.await()
        val res = withContext(longDispatcher) {
            val raw = Python.getInstance()
                .getModule("src.android_runtime")
                .callAttr("export_debug_logs_zip")
            val pyJson = Python.getInstance().getModule("json").callAttr("dumps", raw).toString()
            JSONObject(pyJson)
        }
        if (res.optBoolean("ok", false)) {
            val path = res.optString("path", "")
            val act = activityRef?.get()
            if (path.isNotBlank() && act != null) {
                val shared = withContext(Dispatchers.Main) {
                    ExportManager.shareFile(act, File(path), "application/zip", "Export TradeBot0 Debug Logs")
                }
                if (!shared) {
                    return JSONObject()
                        .put("ok", false)
                        .put("error", "No compatible app available to share debug logs.")
                }
            }
        }
        return res
    }

    fun suspendBackground() {
        if (!initReady.isCompleted) return
        runCatching {
            Python.getInstance().getModule("src.android_runtime").callAttr("suspend_background")
        }
    }

    fun resumeForeground() {
        if (!initReady.isCompleted) return
        runCatching {
            Python.getInstance().getModule("src.android_runtime").callAttr("resume_foreground")
        }
    }

    fun reconnectNetwork() {
        if (!initReady.isCompleted) return
        runCatching {
            Python.getInstance().getModule("src.android_runtime").callAttr("reconnect_network")
        }
    }

    suspend fun removeApiKey(): JSONObject {
        initReady.await()
        keyVault.saveApiKey("")
        withContext(longDispatcher) {
            Python.getInstance()
                .getModule("src.android_runtime")
                .callAttr("set_runtime_api_key", "")
        }
        val res = callBridge("remove_api_key", JSONArray())
        return if (res is JSONObject) res else JSONObject().put("ok", true)
    }

    suspend fun deleteAllLocalData(): JSONObject {
        initReady.await()
        keyVault.saveApiKey("")
        withContext(longDispatcher) {
            Python.getInstance()
                .getModule("src.android_runtime")
                .callAttr("set_runtime_api_key", "")
        }
        val res = callBridge("delete_all_local_data", JSONArray())
        activityRef?.get()?.let { act ->
            act.clearWebViewLocalData()
            withContext(longDispatcher) {
                ExportManager.pruneOldExports(act.applicationContext, maxAgeMs = 0L)
                UpdateInstaller.cleanupCachedUpdates(act.applicationContext)
            }
        }
        return if (res is JSONObject) res else JSONObject().put("ok", true)
    }
}
