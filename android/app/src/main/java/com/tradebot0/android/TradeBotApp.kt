package com.tradebot0.android

import android.app.Application
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.tradebot0.android.bridge.PythonEngineClient
import com.tradebot0.android.platform.NetworkMonitor
import com.tradebot0.android.security.ApiKeyVault
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

@OptIn(ExperimentalCoroutinesApi::class)
class TradeBotApp : Application(), DefaultLifecycleObserver {
    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val lifecycleDispatcher = Dispatchers.IO.limitedParallelism(1)

    @Volatile
    private var inForeground: Boolean = true

    lateinit var keyVault: ApiKeyVault
        private set

    lateinit var engineClient: PythonEngineClient
        private set

    private lateinit var networkMonitor: NetworkMonitor

    override fun onCreate() {
        super<Application>.onCreate()

        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }

        keyVault = ApiKeyVault(this)
        engineClient = PythonEngineClient(keyVault)
        networkMonitor = NetworkMonitor(this) {
            appScope.launch(Dispatchers.IO) {
                engineClient.reconnectNetwork()
            }
        }
        networkMonitor.start()

        ProcessLifecycleOwner.get().lifecycle.addObserver(this)

        appScope.launch(Dispatchers.IO) {
            try {
                val apiKey = keyVault.loadApiKey()
                val py = Python.getInstance()
                val runtimeMod = py.getModule("src.android_runtime")
                runtimeMod.callAttr("init_runtime", filesDir.absolutePath, apiKey)
                engineClient.initReady.complete(Unit)
                if (!inForeground) {
                    appScope.launch(lifecycleDispatcher) {
                        engineClient.suspendBackground()
                    }
                }
            } catch (exc: Throwable) {
                engineClient.initReady.completeExceptionally(exc)
            }
        }
    }

    override fun onStart(owner: LifecycleOwner) {
        inForeground = true
        appScope.launch(lifecycleDispatcher) {
            engineClient.resumeForeground()
        }
    }

    override fun onStop(owner: LifecycleOwner) {
        inForeground = false
        appScope.launch(lifecycleDispatcher) {
            engineClient.suspendBackground()
        }
    }
}
