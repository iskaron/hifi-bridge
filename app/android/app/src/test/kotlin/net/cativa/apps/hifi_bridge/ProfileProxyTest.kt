package net.cativa.apps.hifi_bridge

import android.app.Application
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothProfile
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import java.util.concurrent.CyclicBarrier
import kotlin.concurrent.thread
import net.cativa.apps.hifi_bridge.widget.SystemBluetooth
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadows.ShadowBluetoothAdapter

/** A system that answers a profile proxy request only when the test says so. */
@Implements(BluetoothAdapter::class)
class LateProxyAdapter : ShadowBluetoothAdapter() {
    @Implementation
    override fun getProfileProxy(context: Context, listener: BluetoothProfile.ServiceListener, profile: Int): Boolean {
        requests.add(listener)
        if (accept) onRequest(listener)
        return accept
    }

    @Implementation
    override fun closeProfileProxy(profile: Int, proxy: BluetoothProfile) {
        synchronized(released) { released.add(proxy) }
    }

    companion object {
        var accept = true
        var onRequest: (BluetoothProfile.ServiceListener) -> Unit = {}
        val requests = mutableListOf<BluetoothProfile.ServiceListener>()
        val released = mutableListOf<BluetoothProfile>()
    }
}

private class Profile : BluetoothProfile {
    override fun getConnectedDevices() = emptyList<BluetoothDevice>()
    override fun getDevicesMatchingConnectionStates(states: IntArray) = emptyList<BluetoothDevice>()
    override fun getConnectionState(device: BluetoothDevice) = BluetoothProfile.STATE_DISCONNECTED
}

/** The A2DP profile proxy of the real [SystemBluetooth]: released exactly once, whenever it arrives. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class, shadows = [LateProxyAdapter::class])
class ProfileProxyTest {
    private val phone get() = SystemBluetooth(ApplicationProvider.getApplicationContext<Application>())
    private val proxy = Profile()

    @Before
    fun reset() {
        LateProxyAdapter.accept = true
        LateProxyAdapter.onRequest = {}
        LateProxyAdapter.requests.clear()
        LateProxyAdapter.released.clear()
    }

    private fun answer(p: BluetoothProfile = proxy) =
        LateProxyAdapter.requests.single().onServiceConnected(BluetoothProfile.A2DP, p)

    private fun released() = synchronized(LateProxyAdapter.released) { LateProxyAdapter.released.toList() }

    @Test
    fun answeredInTimeIsReleasedOnceAlsoWhenClosedTwice() {
        LateProxyAdapter.onRequest = { it.onServiceConnected(BluetoothProfile.A2DP, proxy) }
        val p = phone
        p.connected()
        p.close()
        p.close()
        assertEquals(listOf(proxy), released())
    }

    @Test
    fun answerAfterCloseIsReleasedAtOnce() {
        val p = phone
        assertEquals(emptySet<String>(), p.connected()) // timed out
        p.close()
        answer()
        answer()
        assertEquals("nobody closes again", listOf(proxy), released())
        p.close()
        assertEquals(listOf(proxy), released())
    }

    @Test
    fun answerAfterTheTimeoutButBeforeCloseIsReleasedByClose() {
        val p = phone
        p.connected()
        answer()
        answer()
        assertEquals(emptyList<BluetoothProfile>(), released())
        p.close()
        assertEquals(listOf(proxy), released())
    }

    @Test
    fun oneRequestHoweverOftenItIsAsked() {
        val p = phone
        p.connected()
        p.connected()
        assertEquals(1, LateProxyAdapter.requests.size)
        p.close()
        answer()
        assertEquals(listOf(proxy), released())
    }

    @Test
    fun aDisconnectedServiceIsStillReleased() {
        LateProxyAdapter.onRequest = { it.onServiceConnected(BluetoothProfile.A2DP, proxy) }
        val p = phone
        p.connected()
        LateProxyAdapter.requests.single().onServiceDisconnected(BluetoothProfile.A2DP)
        p.close()
        assertEquals(listOf(proxy), released())
    }

    @Test
    fun aRefusedRequestHoldsNothingAndMayBeRepeated() {
        LateProxyAdapter.accept = false
        val p = phone
        p.connected()
        p.connected()
        assertEquals(2, LateProxyAdapter.requests.size)
        p.close()
        assertEquals(emptyList<BluetoothProfile>(), released())
    }

    @Test
    fun answerRacingCloseIsReleasedExactlyOnce() {
        repeat(200) {
            reset()
            val p = phone
            // The request is made by a caller that is interrupted at once, so no round waits for the timeout.
            val caller = thread { runCatching { p.connected() } }
            while (synchronized(LateProxyAdapter.requests) { LateProxyAdapter.requests.isEmpty() } && caller.isAlive) Thread.yield()
            val together = CyclicBarrier(2)
            val system = thread {
                together.await()
                answer()
            }
            together.await()
            p.close()
            system.join(5000)
            caller.interrupt()
            caller.join(5000)
            assertEquals("round $it", listOf(proxy), released())
        }
    }
}
