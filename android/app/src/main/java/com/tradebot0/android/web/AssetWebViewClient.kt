package com.tradebot0.android.web

import android.content.Context
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewClientCompat
import android.webkit.WebView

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
        }
        return resp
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
        val origin = "${uri.scheme}://${uri.host}"
        return origin != ASSET_ORIGIN
    }
}
