package com.tradebot0.android.bridge

import android.webkit.WebView
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import com.tradebot0.android.BuildConfig
import com.tradebot0.android.MainActivity
import com.tradebot0.android.platform.UpdateInstaller
import com.tradebot0.android.web.AssetWebViewClient
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject

class WebBridgeRouter(
    private val activity: MainActivity,
    private val scope: CoroutineScope,
    private val engineClient: PythonEngineClient,
) {
    fun attach(webView: WebView) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            return
        }
        val allowedOrigins = setOf(AssetWebViewClient.ASSET_ORIGIN)
        WebViewCompat.addWebMessageListener(
            webView,
            "tb0Native",
            allowedOrigins,
        ) { _, message, sourceOrigin, isMainFrame, replyProxy ->
            if (!isMainFrame || sourceOrigin.toString() != AssetWebViewClient.ASSET_ORIGIN) {
                return@addWebMessageListener
            }
            val raw = message.data ?: return@addWebMessageListener
            scope.launch(Dispatchers.Default) {
                val req = runCatching { JSONObject(raw) }.getOrNull() ?: return@launch
                val id = req.opt("id")
                val kind = req.optString("kind", "bridge")
                val method = req.optString("method", "")
                val args = req.optJSONArray("args") ?: JSONArray()

                val reply = JSONObject().put("id", id)
                try {
                    val result: Any? = when (kind) {
                        "bridge" -> engineClient.callBridge(method, args)
                        "android" -> handleAndroidAction(method, args)
                        else -> throw IllegalArgumentException("Unsupported bridge kind: $kind")
                    }
                    reply.put("ok", true).put("data", result ?: JSONObject.NULL)
                } catch (ce: CancellationException) {
                    throw ce
                } catch (exc: Throwable) {
                    reply.put("ok", false).put("error", exc.message ?: exc.javaClass.simpleName)
                }

                val replyJson = reply.toString()
                scope.launch(Dispatchers.Main) {
                    runCatching {
                        replyProxy.postMessage(replyJson)
                    }
                }
            }
        }
    }

    private suspend fun handleAndroidAction(method: String, args: JSONArray): Any? {
        return when (method) {
            "exportDebugLogs" -> engineClient.exportDebugLogs()
            "removeApiKey" -> engineClient.removeApiKey()
            "deleteAllLocalData" -> engineClient.deleteAllLocalData()
            "setKeepScreenOn" -> {
                val enabled = args.optBoolean(0, false)
                activity.setKeepScreenOn(enabled)
                JSONObject().put("ok", true).put("enabled", enabled)
            }
            "downloadAndInstallUpdate" -> {
                val url = args.optString(0, "")
                val sha = args.optString(1, "")
                val res = UpdateInstaller.downloadAndInstall(activity, url, sha)
                JSONObject().put("ok", res.ok).put("message", res.message)
            }
            "getAppInfo" -> JSONObject()
                .put("versionName", BuildConfig.VERSION_NAME)
                .put("versionCode", BuildConfig.VERSION_CODE)
                .put("allowSelfUpdate", BuildConfig.ALLOW_SELF_UPDATE_INSTALL)
            else -> throw IllegalArgumentException("Unknown android action: $method")
        }
    }
}
