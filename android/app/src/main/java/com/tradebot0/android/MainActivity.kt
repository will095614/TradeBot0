package com.tradebot0.android

import android.annotation.SuppressLint
import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.RoundedCorner
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.webkit.CookieManager
import android.webkit.WebSettings
import android.webkit.WebStorage
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.updatePadding
import androidx.lifecycle.lifecycleScope
import com.tradebot0.android.bridge.WebBridgeRouter
import com.tradebot0.android.platform.ExportManager
import com.tradebot0.android.platform.UpdateInstaller
import com.tradebot0.android.web.AssetWebViewClient
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withContext
import java.io.File
import java.util.Locale

class MainActivity : AppCompatActivity() {
    private lateinit var rootContainer: FrameLayout
    private lateinit var webView: WebView
    private var pendingExportUriDeferred: CompletableDeferred<Uri?>? = null
    private val exportPickerMutex = Mutex()
    private var latestInsetsScript: String? = null
    private var lastWindowInsets: WindowInsetsCompat? = null

    private val createDocumentLauncher = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        val uri = if (result.resultCode == Activity.RESULT_OK) result.data?.data else null
        pendingExportUriDeferred?.complete(uri)
        pendingExportUriDeferred = null
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)

        lifecycleScope.launch(Dispatchers.IO) {
            ExportManager.pruneOldExports(applicationContext)
            UpdateInstaller.cleanupCachedUpdates(applicationContext)
        }

        WindowCompat.getInsetsController(window, window.decorView).apply {
            isAppearanceLightStatusBars = false
            isAppearanceLightNavigationBars = false
        }

        val app = application as TradeBotApp
        app.engineClient.attachActivity(this)

        rootContainer = FrameLayout(this).apply {
            setBackgroundColor(Color.parseColor("#030914"))
            layoutParams = ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT,
            )
        }

        webView = WebView(this).apply {
            setBackgroundColor(Color.parseColor("#030914"))
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT,
            )
            overScrollMode = WebView.OVER_SCROLL_IF_CONTENT_SCROLLS
            isVerticalScrollBarEnabled = true
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                allowFileAccess = false
                allowContentAccess = false
                mediaPlaybackRequiresUserGesture = true
                defaultFontSize = 16
                defaultFixedFontSize = 13
                minimumFontSize = 1
                minimumLogicalFontSize = 1
                useWideViewPort = true
                loadWithOverviewMode = true
                setSupportZoom(true)
                builtInZoomControls = false
                displayZoomControls = false
                mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            }
        }
        rootContainer.addView(webView)
        setContentView(rootContainer)

        CookieManager.getInstance().apply {
            setAcceptCookie(false)
            setAcceptThirdPartyCookies(webView, false)
        }

        ViewCompat.setOnApplyWindowInsetsListener(rootContainer) { view, windowInsets ->
            lastWindowInsets = windowInsets
            recomputeInsets(view, windowInsets)
            windowInsets
        }
        rootContainer.addOnLayoutChangeListener { v, left, _, right, _, oldLeft, _, oldRight, _ ->
            if ((right - left) != (oldRight - oldLeft)) {
                lastWindowInsets?.let { recomputeInsets(v, it) }
            }
        }

        webView.webViewClient = AssetWebViewClient(this) { pushInsetsToWebView() }
        WebBridgeRouter(this, lifecycleScope, app.engineClient).attach(webView)
        webView.loadUrl(AssetWebViewClient.ENTRY_URL)

        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    if (isFinishing || isDestroyed) return
                    webView.evaluateJavascript(
                        "(window.tb0HandleAndroidBack ? window.tb0HandleAndroidBack() : 'exit')",
                    ) { value ->
                        if (!isFinishing && !isDestroyed && (value == "\"exit\"" || value == "null")) {
                            finish()
                        }
                    }
                }
            },
        )
    }

    override fun onResume() {
        super.onResume()
        webView.onResume()
        val app = application as TradeBotApp
        if (app.keyVault.consumeCorruptionNotice()) {
            Toast.makeText(
                this,
                "Android Keystore reset detected. Please re-enter your Gemini API key in AI Setup.",
                Toast.LENGTH_LONG,
            ).show()
        }
    }

    override fun onPause() {
        webView.onPause()
        super.onPause()
    }

    override fun onDestroy() {
        val app = application as TradeBotApp
        app.engineClient.attachActivity(null)
        if (::rootContainer.isInitialized && ::webView.isInitialized) {
            runCatching { rootContainer.removeView(webView) }
        }
        if (::webView.isInitialized) {
            webView.destroy()
        }
        super.onDestroy()
    }

    suspend fun saveExportViaPicker(sourceFile: File, mimeType: String): Boolean {
        if (!exportPickerMutex.tryLock()) {
            withContext(Dispatchers.IO) {
                runCatching { if (sourceFile.isFile) sourceFile.delete() }
            }
            return false
        }
        try {
            val deferred = withContext(Dispatchers.Main) {
                val d = CompletableDeferred<Uri?>()
                pendingExportUriDeferred = d
                try {
                    val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                        addCategory(Intent.CATEGORY_OPENABLE)
                        type = mimeType
                        putExtra(Intent.EXTRA_TITLE, sourceFile.name)
                    }
                    createDocumentLauncher.launch(intent)
                } catch (_: Exception) {
                    pendingExportUriDeferred = null
                    d.complete(null)
                }
                d
            }
            val uri = deferred.await()
            if (uri != null) {
                val copied = withContext(Dispatchers.IO) {
                    ExportManager.copyFileToUri(this@MainActivity, sourceFile, uri)
                }
                if (copied) return true
            }
            return false
        } finally {
            exportPickerMutex.unlock()
            withContext(Dispatchers.IO) {
                runCatching { if (sourceFile.isFile) sourceFile.delete() }
            }
        }
    }

    private fun recomputeInsets(view: View, windowInsets: WindowInsetsCompat) {
        view.updatePadding(0, 0, 0, 0)
        val density = resources.displayMetrics.density.coerceAtLeast(1f)
        val sysBars = windowInsets.getInsets(
            WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout(),
        )
        val ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime())
        val imeExtraPx = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            maxOf(0, ime.bottom - sysBars.bottom)
        } else {
            0
        }

        val cornerPx = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val raw = windowInsets.toWindowInsets()
            val bl = raw?.getRoundedCorner(RoundedCorner.POSITION_BOTTOM_LEFT)?.radius ?: 0
            val br = raw?.getRoundedCorner(RoundedCorner.POSITION_BOTTOM_RIGHT)?.radius ?: 0
            if (bl > 0 && br > 0) minOf(bl, br) else maxOf(bl, br)
        } else {
            0
        }
        val viewWidthPx = view.width.takeIf { it > 0 } ?: resources.displayMetrics.widthPixels
        val densityStr = String.format(Locale.US, "%.4f", density)

        latestInsetsScript = """
            (function(){
              var el = document.documentElement;
              if (!el || !el.style) return;
              var s = el.style;
              var vw = window.innerWidth || 360;
              var scale = ($viewWidthPx > 0 && vw > 0) ? ($viewWidthPx / vw) : $densityStr;
              var rBot = $cornerPx > 0 ? ($cornerPx / scale) : 28.0;
              s.setProperty('--tb0-safe-top', (${sysBars.top} / scale).toFixed(1) + 'px');
              s.setProperty('--tb0-safe-bottom', (${sysBars.bottom} / scale).toFixed(1) + 'px');
              s.setProperty('--tb0-safe-left', (${sysBars.left} / scale).toFixed(1) + 'px');
              s.setProperty('--tb0-safe-right', (${sysBars.right} / scale).toFixed(1) + 'px');
              s.setProperty('--tb0-ime-bottom', ($imeExtraPx / scale).toFixed(1) + 'px');
              s.setProperty('--tb0-screen-radius-bottom', rBot.toFixed(1) + 'px');
              window.dispatchEvent(new CustomEvent('tb0insets'));
            })();
        """.trimIndent()
        pushInsetsToWebView()
    }

    fun clearWebViewLocalData() {
        runOnUiThread {
            runCatching { WebStorage.getInstance().deleteAllData() }
            runCatching { CookieManager.getInstance().removeAllCookies(null) }
            if (::webView.isInitialized) {
                runCatching { webView.clearCache(true) }
                runCatching { webView.clearHistory() }
            }
        }
    }

    private fun pushInsetsToWebView() {
        val script = latestInsetsScript ?: return
        if (!::webView.isInitialized) return
        runOnUiThread {
            webView.evaluateJavascript(script, null)
        }
    }

    fun setKeepScreenOn(enabled: Boolean) {
        runOnUiThread {
            if (enabled) {
                window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            } else {
                window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            }
        }
    }
}
