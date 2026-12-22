package com.cover100.buddy

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.net.Inet4Address
import java.util.Locale
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Discovers the ESP32 Buddy HTTP service (_http._tcp., instance "buddy") on the LAN via NsdManager
 * when .local mDNS resolution fails in Android WebView.
 */
class BuddyNsdResolver(context: Context) {
    private val nsdManager = context.applicationContext.getSystemService(Context.NSD_SERVICE) as? NsdManager
    private val mainHandler = Handler(Looper.getMainLooper())
    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var activeCallback: Any? = null
    private var resolveExecutor: ExecutorService? = null
    private var timeoutRunnable: Runnable? = null
    private val finished = AtomicBoolean(false)

    fun discover(
        timeoutMs: Long = 6_000L,
        onResolved: (String) -> Unit,
        onNotFound: () -> Unit
    ) {
        stop()
        val manager = nsdManager
        if (manager == null) {
            onNotFound()
            return
        }

        finished.set(false)

        val timeout = Runnable {
            if (finished.compareAndSet(false, true)) {
                stopInternal()
                onNotFound()
            }
        }
        timeoutRunnable = timeout
        mainHandler.postDelayed(timeout, timeoutMs)

        val listener = object : NsdManager.DiscoveryListener {
            override fun onStartDiscoveryFailed(serviceType: String?, errorCode: Int) {
                failNotFound(onNotFound)
            }

            override fun onStopDiscoveryFailed(serviceType: String?, errorCode: Int) {
                // No-op
            }

            override fun onDiscoveryStarted(serviceType: String?) {
                // Waiting for Buddy service
            }

            override fun onDiscoveryStopped(serviceType: String?) {
                // No-op
            }

            override fun onServiceFound(serviceInfo: NsdServiceInfo) {
                if (finished.get()) return
                val name = serviceInfo.serviceName?.lowercase(Locale.ROOT).orEmpty()
                if (!name.contains("buddy")) return
                resolveMatchingService(manager, serviceInfo, onResolved)
            }

            override fun onServiceLost(serviceInfo: NsdServiceInfo) {
                // No-op
            }
        }

        discoveryListener = listener
        try {
            manager.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (_: Exception) {
            failNotFound(onNotFound)
        }
    }

    private fun resolveMatchingService(
        manager: NsdManager,
        serviceInfo: NsdServiceInfo,
        onResolved: (String) -> Unit
    ) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            val executor = resolveExecutor ?: Executors.newSingleThreadExecutor().also { resolveExecutor = it }
            val callback = object : NsdManager.ServiceInfoCallback {
                override fun onServiceInfoCallbackRegistrationFailed(errorCode: Int) = Unit

                override fun onServiceUpdated(info: NsdServiceInfo) {
                    val host = info.hostAddresses
                        .firstOrNull { it is Inet4Address }?.hostAddress
                        ?: info.hostAddresses.firstOrNull()?.hostAddress
                        ?: return
                    val url = BuddyUrlConfig.buildUrlFromHostPort(host, info.port)
                    deliverResolved(url, onResolved)
                }

                override fun onServiceLost() = Unit
                override fun onServiceInfoCallbackUnregistered() = Unit
            }
            activeCallback = callback
            try {
                manager.registerServiceInfoCallback(serviceInfo, executor, callback)
            } catch (_: Exception) {
                // Ignore; timeout will trigger onNotFound
            }
        } else {
            @Suppress("DEPRECATION")
            manager.resolveService(serviceInfo, object : NsdManager.ResolveListener {
                override fun onResolveFailed(info: NsdServiceInfo?, errorCode: Int) = Unit

                override fun onServiceResolved(info: NsdServiceInfo) {
                    val host = info.host?.hostAddress ?: return
                    val url = BuddyUrlConfig.buildUrlFromHostPort(host, info.port)
                    deliverResolved(url, onResolved)
                }
            })
        }
    }

    private fun deliverResolved(url: String, onResolved: (String) -> Unit) {
        if (finished.compareAndSet(false, true)) {
            mainHandler.post {
                stopInternal()
                onResolved(url)
            }
        }
    }

    private fun failNotFound(onNotFound: () -> Unit) {
        if (finished.compareAndSet(false, true)) {
            mainHandler.post {
                stopInternal()
                onNotFound()
            }
        }
    }

    fun stop() {
        finished.set(true)
        stopInternal()
    }

    private fun stopInternal() {
        timeoutRunnable?.let { mainHandler.removeCallbacks(it) }
        timeoutRunnable = null

        val manager = nsdManager
        discoveryListener?.let { listener ->
            try {
                manager?.stopServiceDiscovery(listener)
            } catch (_: Exception) {
                // Already stopped
            }
        }
        discoveryListener = null

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            (activeCallback as? NsdManager.ServiceInfoCallback)?.let { cb ->
                try {
                    manager?.unregisterServiceInfoCallback(cb)
                } catch (_: Exception) {
                    // Already unregistered
                }
            }
        }
        activeCallback = null

        resolveExecutor?.shutdownNow()
        resolveExecutor = null
    }

    companion object {
        private const val SERVICE_TYPE = "_http._tcp."
    }
}
