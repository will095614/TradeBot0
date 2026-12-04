package com.tradebot0.android.platform

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong

class NetworkMonitor(
    context: Context,
    private val onNetworkChanged: () -> Unit,
) {
    private val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
    private val hasSeenInitial = AtomicBoolean(false)
    private val lastNetHandle = AtomicLong(-1L)
    private val registered = AtomicBoolean(false)

    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            val handle = network.networkHandle
            val prev = lastNetHandle.getAndSet(handle)
            if (!hasSeenInitial.getAndSet(true)) {
                return
            }
            if (prev != handle) {
                onNetworkChanged()
            }
        }

        override fun onLost(network: Network) {
            if (lastNetHandle.get() == network.networkHandle) {
                lastNetHandle.set(-1L)
            }
        }
    }

    fun start() {
        val manager = cm ?: return
        if (registered.compareAndSet(false, true)) {
            runCatching {
                manager.registerDefaultNetworkCallback(callback)
            }.onFailure {
                registered.set(false)
            }
        }
    }

    fun stop() {
        val manager = cm ?: return
        if (registered.compareAndSet(true, false)) {
            runCatching {
                manager.unregisterNetworkCallback(callback)
            }
        }
    }
}
