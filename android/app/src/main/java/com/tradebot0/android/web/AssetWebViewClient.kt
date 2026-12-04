package com.tradebot0.android.web

import android.content.Context
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewClientCompat
import java.io.ByteArrayInputStream
import java.util.Locale

class AssetWebViewClient(
    context: Context,
    private val onPageReady: (() -> Unit)? = null,
) : WebViewClientCompat() {
    companion object {
        const val ASSET_ORIGIN = "https://appassets.androidplatform.net"
        const val ENTRY_URL = "$ASSET_ORIGIN/assets/index.html"
    }

    private val assetLoader = WebViewAssetLoader.Builder()
        .setDomain("appassets.androidplatform.net")
        .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(context))
        .build()

    override fun shouldInterceptRequest(
        view: WebView,
        request: WebResourceRequest,
    ): WebResourceResponse? {
        val resp = assetLoader.shouldInterceptRequest(request.url)
        if (resp != null && request.url.path?.endsWith(".woff2", ignoreCase = true) == true) {
            resp.mimeType = "font/woff2"
            return resp
        }
        if (resp != null) return resp
        val uri = request.url
        val scheme = uri.scheme?.lowercase(Locale.US).orEmpty()
        val host = uri.host?.lowercase(Locale.US).orEmpty()
        if ("$scheme://$host" == ASSET_ORIGIN) {
            return WebResourceResponse(
                "text/plain",
                "utf-8",
                404,
                "Not Found",
                emptyMap(),
                ByteArrayInputStream(ByteArray(0)),
            )
        }
        return null
    }

    override fun onPageFinished(view: WebView, url: String) {
        super.onPageFinished(view, url)
        onPageReady?.invoke()
    }

    override fun shouldOverrideUrlLoading(
        view: WebView,
        request: WebResourceRequest,
    ): Boolean {
        val uri = request.url
        val scheme = uri.scheme?.lowercase(Locale.US).orEmpty()
        val host = uri.host?.lowercase(Locale.US).orEmpty()
        val portOk = uri.port == -1
        return !portOk || "$scheme://$host" != ASSET_ORIGIN
    }

    override fun onRenderProcessGone(
        view: WebView,
        detail: RenderProcessGoneDetail,
    ): Boolean {
        view.post {
            runCatching { view.loadUrl(ENTRY_URL) }
        }
        return true
    }
}
