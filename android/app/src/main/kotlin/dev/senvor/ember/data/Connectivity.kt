package dev.senvor.ember.data

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Whether the phone has a working internet connection, as one [online] flow.
 * Fed by the system's default-network callback, so it changes the moment Wi-Fi or
 * mobile data drops or comes back. Tests set [override] to fake being offline.
 */
object Connectivity {
    private val system = MutableStateFlow(true)
    private val _online = MutableStateFlow(true)
    val online: StateFlow<Boolean> = _online.asStateFlow()

    /** Tests only: true/false forces the state, null goes back to the real network. */
    @Volatile var override: Boolean? = null
        set(value) { field = value; publish() }

    private var started = false

    fun start(context: Context) {
        if (started) return
        started = true
        val cm = context.getSystemService(ConnectivityManager::class.java) ?: return
        system.value = cm.activeNetwork?.let { cm.getNetworkCapabilities(it) }?.usable() ?: false
        publish()
        runCatching {
            cm.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
                override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                    system.value = caps.usable(); publish()
                }
                override fun onLost(network: Network) { system.value = false; publish() }
                override fun onUnavailable() { system.value = false; publish() }
            })
        }
    }

    /** Right now, without waiting for a flow collector. */
    val isOnline: Boolean get() = _online.value

    private fun publish() { _online.value = override ?: system.value }

    // INTERNET only, not VALIDATED: some networks (and emulators) never finish
    // validation, and calling those offline would hide Home from people who are online.
    private fun NetworkCapabilities.usable(): Boolean =
        hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
}
