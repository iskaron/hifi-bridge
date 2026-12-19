package net.cativa.apps.hifi_bridge.widget

import android.Manifest
import android.app.Activity
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.companion.AssociationInfo
import android.companion.AssociationRequest
import android.companion.BluetoothDeviceFilter
import android.companion.CompanionDeviceManager
import android.content.Context
import android.content.IntentSender
import android.content.pm.PackageManager
import android.os.Build
import androidx.annotation.RequiresApi
import java.util.Collections
import java.util.IdentityHashMap
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/** The parts of the public Android API the link uses. */
interface PhoneBluetooth : AutoCloseable {
    val sdkFull: Int
    fun permitted(): Boolean
    fun enabled(): Boolean

    /** Every paired device: the class a device announces says nothing reliable about being the bridge. */
    fun devices(): List<Device>

    /** Addresses that have media audio (A2DP) connected right now; empty if unknown. Not for the main thread. */
    fun connected(): Set<String>
    fun bonded(address: String): Boolean
    fun associated(address: String): Boolean

    /** A2DP connection state of exactly this device; null: the system did not answer. Not for the main thread. */
    fun a2dp(address: String): Int?
    fun connect(address: String): Int
    fun disconnect(address: String): Int

    /** Asks the system to associate exactly this device (its own confirmation dialog), then calls [done]. */
    fun associate(activity: Activity, address: String, done: (Boolean) -> Unit)
    override fun close() {}
}

/**
 * The profile proxy of one [SystemBluetooth]. The system answers when it likes, also after the caller stopped waiting
 * or closed: every proxy it hands out is released exactly once.
 */
private class ProfileLease(
    private val request: (BluetoothProfile.ServiceListener) -> Boolean,
    private val release: (BluetoothProfile) -> Unit,
) : AutoCloseable {
    private val answered = CountDownLatch(1)
    private var asked = false
    private var closed = false
    private var usable: BluetoothProfile? = null
    private val held = proxies()
    private val released = proxies()

    private fun proxies(): MutableSet<BluetoothProfile> = Collections.newSetFromMap(IdentityHashMap())

    private val listener = object : BluetoothProfile.ServiceListener {
        override fun onServiceConnected(id: Int, proxy: BluetoothProfile) {
            val late = synchronized(this@ProfileLease) {
                if (!closed) {
                    held.add(proxy)
                    usable = proxy
                }
                closed && released.add(proxy)
            }
            if (late) release(proxy)
            answered.countDown()
        }

        override fun onServiceDisconnected(id: Int) {
            synchronized(this@ProfileLease) { usable = null } // still ours to release
        }
    }

    /** Null if closed, refused or not (yet) answered. Waits: not for the main thread. */
    fun get(): BluetoothProfile? {
        synchronized(this) {
            if (closed) return null
            if (!asked) asked = request(listener)
            if (!asked) return null
        }
        answered.await(2, TimeUnit.SECONDS)
        return synchronized(this) { usable }
    }

    override fun close() {
        val drop = synchronized(this) {
            closed = true
            usable = null
            held.filter { released.add(it) }.also { held.clear() }
        }
        drop.forEach(release)
        answered.countDown()
    }
}

@Suppress("MissingPermission") // every caller checks permitted(); a SecurityException is handled by Link
class SystemBluetooth(private val context: Context) : PhoneBluetooth {
    private val adapter get() = context.getSystemService(BluetoothManager::class.java)?.adapter
    private val mediaProfile = ProfileLease(
        { adapter?.getProfileProxy(context, it, BluetoothProfile.A2DP) == true },
        { adapter?.closeProfileProxy(BluetoothProfile.A2DP, it) },
    )

    override val sdkFull: Int
        get() = if (Build.VERSION.SDK_INT >= 36) Build.VERSION.SDK_INT_FULL else Build.VERSION.SDK_INT * 100_000

    override fun permitted() = Build.VERSION.SDK_INT < 31 ||
        context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED

    override fun enabled() = adapter?.isEnabled == true

    private fun bondedDevices(): Set<BluetoothDevice> = adapter?.bondedDevices ?: emptySet()

    private fun device(address: String) = bondedDevices().firstOrNull { it.address.equals(address, ignoreCase = true) }

    override fun devices() = bondedDevices().map {
        val alias = if (Build.VERSION.SDK_INT >= 30) it.alias?.trim().orEmpty() else ""
        val name = it.name?.trim().orEmpty()
        val shown = alias.ifEmpty { name }
        Device(it.address, shown, if (name != shown) name else "")
    }

    override fun bonded(address: String) = device(address) != null

    private val companions get() = context.getSystemService(CompanionDeviceManager::class.java)

    @RequiresApi(33)
    private fun mine(address: String): List<AssociationInfo> =
        companions?.myAssociations.orEmpty().filter { it.deviceMacAddress?.toString().equals(address, ignoreCase = true) }

    override fun associated(address: String) = Build.VERSION.SDK_INT >= 33 && mine(address).isNotEmpty()

    override fun a2dp(address: String): Int? {
        val target = device(address) ?: return null
        return media()?.getConnectionState(target)
    }

    override fun connected(): Set<String> = media()?.connectedDevices.orEmpty().map { it.address }.toSet()

    private fun media() = mediaProfile.get()

    @RequiresApi(37)
    private fun send(address: String, connect: Boolean): Int {
        val target = device(address) ?: return -1
        return if (connect) target.connect() else target.disconnect()
    }

    override fun connect(address: String) = if (Build.VERSION.SDK_INT >= 37) send(address, true) else -1
    override fun disconnect(address: String) = if (Build.VERSION.SDK_INT >= 37) send(address, false) else -1

    override fun associate(activity: Activity, address: String, done: (Boolean) -> Unit) {
        val manager = companions
        if (Build.VERSION.SDK_INT < 33 || manager == null) return done(false)
        // Only one device is controlled: once this one is confirmed, this app's earlier associations end.
        fun confirmed() {
            manager.myAssociations.filter { !it.deviceMacAddress?.toString().equals(address, ignoreCase = true) }
                .forEach { manager.disassociate(it.id) }
            done(true)
        }
        if (mine(address).isNotEmpty()) return confirmed()
        val request = AssociationRequest.Builder()
            .addDeviceFilter(BluetoothDeviceFilter.Builder().setAddress(address.uppercase()).build())
            .setSingleDevice(true)
            .build()
        manager.associate(request, activity.mainExecutor, object : CompanionDeviceManager.Callback() {
            override fun onAssociationPending(intentSender: IntentSender) {
                activity.startIntentSenderForResult(intentSender, 1, null, 0, 0, 0)
            }
            override fun onAssociationCreated(associationInfo: AssociationInfo) = confirmed()
            override fun onFailure(error: CharSequence?) = done(false)
        })
    }

    override fun close() = mediaProfile.close()
}
