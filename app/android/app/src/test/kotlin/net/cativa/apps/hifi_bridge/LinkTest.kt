package net.cativa.apps.hifi_bridge

import android.app.Activity
import android.app.AlertDialog
import android.Manifest
import android.app.Application
import android.bluetooth.BluetoothClass
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.appwidget.AppWidgetManager
import android.bluetooth.BluetoothA2dp
import android.bluetooth.BluetoothProfile
import android.content.DialogInterface
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Parcel
import android.os.Looper
import android.provider.Settings
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.ListView
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import java.io.File
import java.util.concurrent.AbstractExecutorService
import java.util.concurrent.TimeUnit
import net.cativa.apps.hifi_bridge.widget.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowDialog

private const val BRIDGE = "AA:BB:CC:00:00:01"

/** A scripted phone: the real connect()/disconnect() exist only on SDK 37.0, which Robolectric does not simulate. */
private class FakePhone : PhoneBluetooth {
    override var sdkFull = 3_700_000
    var permission = true
    var on = true
    var bonded = true
    var associated = true
    var state: Int? = BluetoothProfile.STATE_DISCONNECTED

    /** The states the profile goes through after a request, one per later read. */
    var then = ArrayDeque<Int>()
    var result = 0
    var refuse = false
    var accept = true
    val calls = mutableListOf<String>()
    var onRead: () -> Unit = {}

    override fun permitted() = permission
    override fun enabled() = on
    var paired = listOf(Device(BRIDGE, "Kitchen Bridge"), Device("AA:BB:CC:00:00:02", "Headphones"))
    var playing = emptySet<String>()
    var chosen = BRIDGE
    override fun devices() = if (bonded) paired else emptyList()
    override fun connected() = playing
    override fun bonded(address: String) = bonded
    override fun associated(address: String) = associated
    override fun a2dp(address: String): Int? {
        assertEquals(chosen, address)
        onRead()
        if (calls.isNotEmpty() && then.isNotEmpty()) state = then.removeFirst()
        return state
    }

    private fun send(what: String): Int {
        if (refuse) throw SecurityException("not associated")
        calls += what
        return result
    }

    override fun connect(address: String) = send("connect $address")
    override fun disconnect(address: String) = send("disconnect $address")
    override fun associate(activity: Activity, address: String, done: (Boolean) -> Unit) {
        calls += "associate $address"
        associated = accept
        done(accept)
    }
}

private class Inline(private val run: (Runnable) -> Unit = { it.run() }) : AbstractExecutorService() {
    override fun execute(command: Runnable) = run(command)
    override fun shutdown() {}
    override fun shutdownNow() = mutableListOf<Runnable>()
    override fun isShutdown() = false
    override fun isTerminated() = false
    override fun awaitTermination(timeout: Long, unit: TimeUnit) = true
}

private object Plain : Vault {
    override fun seal(plain: String) = plain
    override fun open(sealed: String) = sealed
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class LinkTest {
    private val context: Application get() = ApplicationProvider.getApplicationContext()
    private val phone = FakePhone()
    private var now = 1_797_508_980_000L
    private var slept = 0L

    @Before
    fun start() {
        Widgets.vault = { Plain }
        Widgets.executor = Inline()
        Widgets.clock = { now }
        Link.bluetooth = { phone }
        Link.sleep = { slept += it; now += it }
        context.getSharedPreferences("widgets", 0).edit().clear().commit()
    }

    private fun choose() = Link.choose(context, Device(BRIDGE, "Kitchen Bridge"))
    private val manager get() = shadowOf(AppWidgetManager.getInstance(context))
    private fun place(kind: Kind = Kind.LINK) = manager.createWidget(kind.provider, kind.layout)
    private fun view(widget: Int) = manager.getViewFor(widget)
    private fun caption(widget: Int) = view(widget).findViewById<TextView>(R.id.bt_caption).text.toString()
    private fun tap(widget: Int) {
        view(widget).findViewById<View>(R.id.bt).performClick()
        deliver()
    }

    private var delivered = 0

    /** Robolectric records a widget's broadcast but does not run manifest receivers: hand it to the addressed one. */
    private fun deliver() {
        shadowOf(Looper.getMainLooper()).idle()
        val sent = shadowOf(context).broadcastIntents
        for (intent in sent.drop(delivered)) {
            val name = intent.component?.className ?: continue
            (Class.forName(name).getDeclaredConstructor().newInstance() as BroadcastReceiver).onReceive(context, intent)
        }
        delivered = sent.size
    }

    private fun startedActivity() = shadowOf(context).nextStartedActivity

    @Test
    fun onlySdk37AndLaterActsOlderPhonesGetTheSettings() {
        choose()
        for (old in listOf(3_400_000, 3_600_000, 3_600_001)) {
            phone.sdkFull = old
            val widget = place()
            Link.refresh(context)
            assertEquals("Settings", caption(widget))
            tap(widget)
            assertEquals(Settings.ACTION_BLUETOOTH_SETTINGS, startedActivity().action)
            Link.act(context, true)
        }
        assertTrue(phone.calls.isEmpty())
        phone.sdkFull = 3_700_000
        Link.refresh(context)
        assertEquals("Unlinked", caption(place()))
    }

    @Test
    fun connectsAndDisconnectsOnlyAfterTheProfileSaysSo() {
        choose()
        val widget = place()
        Link.refresh(context)
        phone.then = ArrayDeque(listOf(BluetoothProfile.STATE_CONNECTING, BluetoothProfile.STATE_CONNECTING, BluetoothProfile.STATE_CONNECTED))
        tap(widget)
        assertEquals(listOf("connect $BRIDGE"), phone.calls)
        assertEquals("Linked", caption(widget))
        assertTrue(slept > 0)
        // The read before the request still sees the connection, the one after it does not.
        phone.then = ArrayDeque(listOf(BluetoothProfile.STATE_CONNECTED, BluetoothProfile.STATE_DISCONNECTED))
        tap(widget)
        assertEquals(listOf("connect $BRIDGE", "disconnect $BRIDGE"), phone.calls)
        assertEquals("Unlinked", caption(widget))
        assertTrue(view(widget).findViewById<View>(R.id.bt).contentDescription.contains("This phone and Kitchen Bridge: Unlinked. Tap to connect"))
    }

    @Test
    fun aStaleOrBusyTapNeverDoesTheOpposite() {
        choose()
        val widget = place()
        Link.refresh(context) // shows "apart", offers connect
        phone.state = BluetoothProfile.STATE_CONNECTED // connected elsewhere meanwhile
        tap(widget)
        assertTrue(phone.calls.isEmpty())
        assertEquals("Linked", caption(widget))
        phone.state = BluetoothProfile.STATE_CONNECTING
        Link.act(context, false)
        Link.act(context, true)
        assertTrue(phone.calls.isEmpty())
        assertEquals("Wait…", caption(widget))
        // A transitional state that nobody confirmed is not repeated for ever.
        now += 25_000
        Link.redraw(context)
        assertEquals("Check", caption(widget))
    }

    @Test
    fun aSecondTapWhileOneRunsSendsNothing() {
        choose()
        place()
        phone.onRead = { if (phone.calls.size == 1) Link.act(context, true) }
        phone.then = ArrayDeque(listOf(BluetoothProfile.STATE_CONNECTED))
        Link.act(context, true)
        assertEquals(1, phone.calls.size)
    }

    @Test
    fun failuresShowTheRealStateNotSuccess() {
        choose()
        val widget = place()
        phone.result = 8 // rejected: no waiting
        Link.act(context, true)
        assertEquals("Failed", caption(widget))
        assertEquals(0, slept)
        phone.result = 0 // "sent", and nothing happens
        Link.act(context, true)
        assertEquals("Failed", caption(widget))
        assertTrue("waited $slept", slept in 5_000..6_500)
        phone.refuse = true
        Link.act(context, true)
        assertEquals("Failed", caption(widget))
        now += 61_000
        Link.redraw(context)
        assertEquals("Unlinked", caption(widget))
        now += STALE_AFTER_MS
        Link.redraw(context)
        assertEquals("Check", caption(widget))
        tap(widget) // only looks
        assertEquals("Unlinked", caption(widget))
        assertEquals(2, phone.calls.size)
    }

    @Test
    fun aSlowConnectIsStillUnderWayNotFailed() {
        choose()
        val widget = place()
        phone.then = ArrayDeque(List(40) { BluetoothProfile.STATE_CONNECTING })
        Link.act(context, true)
        assertEquals("Wait…", caption(widget))
        phone.then.clear()
        phone.state = BluetoothProfile.STATE_CONNECTED
        Link.refresh(context)
        assertEquals("Linked", caption(widget))
    }

    @Test
    fun lookingAgainKeepsFailedUntilSomethingChanges() {
        choose()
        val widget = place()
        phone.result = 8
        Link.act(context, true)
        now += 30_000
        Link.refresh(context) // a system event, nothing changed
        assertEquals("Failed", caption(widget))
        now += 31_000
        Link.refresh(context) // the repeated look did not extend it
        assertEquals("Unlinked", caption(widget))
        Link.act(context, true)
        phone.state = BluetoothProfile.STATE_CONNECTED
        Link.refresh(context)
        assertEquals("Linked", caption(widget))
    }

    @Test
    fun aSystemEventDuringATapLeavesTheReportToTheTap() {
        choose()
        val widget = place()
        var shownDuringTap: String? = null
        phone.onRead = {
            if (phone.calls.size == 1 && shownDuringTap == null) {
                shownDuringTap = ""
                Link.refresh(context)
                shownDuringTap = caption(widget)
            }
        }
        phone.then = ArrayDeque(listOf(BluetoothProfile.STATE_DISCONNECTED, BluetoothProfile.STATE_CONNECTED))
        Link.act(context, true)
        assertEquals("Wait…", shownDuringTap)
        assertEquals("Linked", caption(widget))
    }

    @Test
    fun anUpdateOfTheTwoCellWidgetDoesItsWorkInOneBroadcast() {
        choose()
        val widget = place(Kind.COMBO)
        Widgets.store(context).assign(widget, "1") // both halves have something to do
        val queued = mutableListOf<Runnable>()
        Widgets.executor = Inline { queued += it }
        phone.state = BluetoothProfile.STATE_CONNECTED
        ComboWidget().onUpdate(context, AppWidgetManager.getInstance(context), intArrayOf(widget))
        assertEquals("one piece of work, so one pending result covers it", 1, queued.size)
        queued.single().run()
        assertEquals("Linked", caption(widget))
    }

    @Test
    fun missingSetupPermissionBondAssociationOrBluetoothSendNothing() {
        val widget = place()
        Link.refresh(context)
        assertEquals("Set up", caption(widget))
        tap(widget)
        assertEquals(BluetoothSetupActivity::class.java.name, startedActivity().component?.className)
        choose()
        val cases = listOf<Pair<String, () -> Unit>>(
            "Allow" to { phone.permission = false },
            "Set up" to { phone.bonded = false },
            "Set up" to { phone.associated = false },
            "BT off" to { phone.on = false },
        )
        for ((expected, break_) in cases) {
            phone.permission = true; phone.bonded = true; phone.associated = true; phone.on = true
            break_()
            Link.refresh(context)
            assertEquals(expected, caption(widget))
            Link.act(context, true)
            Link.act(context, false)
        }
        tap(widget) // Bluetooth is off: the user is sent to the settings; nothing switches it on
        assertEquals(Settings.ACTION_BLUETOOTH_SETTINGS, startedActivity().action)
        assertTrue(phone.calls.isEmpty())
    }

    @Test
    fun twoCellWidgetKeepsPlaybackAndLinkApart() {
        choose()
        // No bridge added, no token, no network: the link works, the playback half asks for a bridge.
        val widget = place(Kind.COMBO)
        Widgets.redraw(context)
        Link.refresh(context)
        assertEquals("Unlinked", caption(widget))
        assertEquals("Choose", view(widget).findViewById<TextView>(R.id.caption).text.toString())
        phone.then = ArrayDeque(listOf(BluetoothProfile.STATE_CONNECTED))
        view(widget).findViewById<View>(R.id.bt_side).performClick()
        deliver()
        assertEquals("Linked", caption(widget))
        assertEquals(listOf("connect $BRIDGE"), phone.calls)
        view(widget).findViewById<View>(R.id.play_side).performClick()
        deliver()
        assertEquals(1, phone.calls.size)
        assertEquals(WidgetConfigActivity::class.java.name, startedActivity().component?.className)
    }

    @Test
    fun systemEventsOnlyMakeTheWidgetReadTheRealState() {
        val events = LinkEvents()
        events.onReceive(context, Intent(BluetoothA2dp.ACTION_CONNECTION_STATE_CHANGED)) // nothing chosen yet
        choose()
        val widget = place()
        Link.refresh(context)
        phone.state = BluetoothProfile.STATE_CONNECTED
        events.onReceive(context, Intent("net.cativa.other"))
        assertEquals("Unlinked", caption(widget))
        // Claims in the intent are ignored: only the profile counts.
        events.onReceive(context, Intent(BluetoothA2dp.ACTION_CONNECTION_STATE_CHANGED).putExtra(BluetoothA2dp.EXTRA_STATE, 0))
        assertEquals("Linked", caption(widget))
        assertTrue(phone.calls.isEmpty())
    }

    private fun setup(): BluetoothSetupActivity {
        val activity = Robolectric.buildActivity(BluetoothSetupActivity::class.java).setup().get()
        shadowOf(Looper.getMainLooper()).idle()
        return activity
    }

    private fun content(activity: Activity) = activity.findViewById<ViewGroup>(android.R.id.content).getChildAt(0)

    @Test
    fun setUpNeedsAnExplicitChoiceAndTheSystemsConfirmation() {
        val activity = setup()
        val list = content(activity) as ListView
        list.performItemClick(list, 2, 2) // row 0 is the explanation
        val dialog = ShadowDialog.getLatestDialog() as AlertDialog
        assertTrue(phone.calls.isEmpty())
        dialog.getButton(DialogInterface.BUTTON_NEGATIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertNull(Link.target(context))
        phone.accept = false
        list.performItemClick(list, 2, 2)
        (ShadowDialog.getLatestDialog() as AlertDialog).getButton(DialogInterface.BUTTON_POSITIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertNull(Link.target(context))
        phone.accept = true
        val again = setup()
        val rows = content(again) as ListView
        rows.performItemClick(rows, 2, 2)
        (ShadowDialog.getLatestDialog() as AlertDialog).getButton(DialogInterface.BUTTON_POSITIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(Device(BRIDGE, "Kitchen Bridge"), Link.target(context))
        assertTrue(again.isFinishing)
        assertEquals(listOf("associate $BRIDGE", "associate $BRIDGE"), phone.calls) // never a connect by itself
    }

    private fun labels(activity: Activity): List<String> {
        val list = content(activity) as ListView
        return (list.headerViewsCount until list.adapter.count).map { list.adapter.getItem(it) as String }
    }

    @Test
    fun aliasesDuplicatesAndNamelessDevicesStayTellable() {
        phone.paired = listOf(
            Device("AA:BB:CC:00:00:05", "Speaker"),
            Device(BRIDGE, "Anlage", "hifi-bridge"),
            Device("AA:BB:CC:00:00:03", ""),
            Device("AA:BB:CC:00:00:04", "Speaker"),
        )
        phone.playing = setOf(BRIDGE)
        phone.chosen = "AA:BB:CC:00:00:05"
        val activity = setup()
        assertEquals(
            listOf(
                "Anlage\nName: hifi-bridge\n● Media audio connected now",
                "Speaker\nAA:BB:CC:00:00:04",
                "Speaker\nAA:BB:CC:00:00:05",
                "Unnamed device\nAA:BB:CC:00:00:03",
            ),
            labels(activity),
        )
        val list = content(activity) as ListView
        list.performItemClick(list, 3, 3) // the second "Speaker": exactly that address
        (ShadowDialog.getLatestDialog() as AlertDialog).getButton(DialogInterface.BUTTON_POSITIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(listOf("associate AA:BB:CC:00:00:05"), phone.calls)
        assertEquals("AA:BB:CC:00:00:05", Link.target(context)?.address)
    }

    @Test
    fun aRefusedConfirmationStaysVisibleAndCanBeRetried() {
        phone.accept = false
        val controller = Robolectric.buildActivity(BluetoothSetupActivity::class.java).setup()
        val activity = controller.get()
        val list = content(activity) as ListView
        list.performItemClick(list, 1, 1)
        (ShadowDialog.getLatestDialog() as AlertDialog).getButton(DialogInterface.BUTTON_POSITIVE).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        controller.pause().resume() // returning from Android's dialog must not wipe the message
        val column = content(activity) as ViewGroup
        assertTrue((column.getChildAt(0) as TextView).text.contains("did not confirm"))
        (column.getChildAt(1) as Button).performClick()
        assertTrue(content(activity) is ListView)
        assertNull(Link.target(context))
    }

    @Test
    fun theRealPhoneListsEveryPairedDeviceWhateverItsClass() {
        val adapter = context.getSystemService(BluetoothManager::class.java).adapter
        shadowOf(context).grantPermissions(Manifest.permission.BLUETOOTH_CONNECT)
        val classes = listOf(
            BluetoothClass.Device.Major.MISC, BluetoothClass.Device.Major.PERIPHERAL, BluetoothClass.Device.Major.PHONE,
            BluetoothClass.Device.Major.NETWORKING, BluetoothClass.Device.Major.AUDIO_VIDEO,
        )
        val bonded = classes.mapIndexed { i, major ->
            adapter.getRemoteDevice("AA:BB:CC:00:00:1$i").also {
                shadowOf(it).setName("device $i")
                // The class has no public constructor; it travels as one int whose major bits these constants are.
                val parcel = Parcel.obtain().apply { writeInt(major); setDataPosition(0) }
                shadowOf(it).setBluetoothClass(BluetoothClass.CREATOR.createFromParcel(parcel))
                assertEquals(major, it.bluetoothClass.majorDeviceClass)
            }
        }
        shadowOf(bonded[0]).setAlias("Anlage")
        shadowOf(adapter).setBondedDevices(bonded.toSet())
        val listed = SystemBluetooth(context).devices().associateBy { it.address }
        assertEquals(classes.size, listed.size)
        assertEquals(Device("AA:BB:CC:00:00:10", "Anlage", "device 0"), listed["AA:BB:CC:00:00:10"])
        assertEquals(Device("AA:BB:CC:00:00:11", "device 1"), listed["AA:BB:CC:00:00:11"])
    }

    @Test
    fun setUpOnAnOlderAndroidOnlyOffersTheSettings() {
        phone.sdkFull = 3_600_000
        val column = content(setup()) as ViewGroup
        (column.getChildAt(1) as Button).performClick()
        assertEquals(Settings.ACTION_BLUETOOTH_SETTINGS, startedActivity().action)
        assertTrue(phone.calls.isEmpty())
    }

    @Test
    @Suppress("DEPRECATION")
    fun manifestAsksOnlyForWhatTheButtonNeeds() {
        val info = context.packageManager.getPackageInfo(
            context.packageName,
            PackageManager.GET_PERMISSIONS or PackageManager.GET_RECEIVERS or PackageManager.GET_ACTIVITIES,
        )
        val asked = info.requestedPermissions.orEmpty().toSet()
        assertTrue("android.permission.BLUETOOTH_CONNECT" in asked)
        for (no in listOf("BLUETOOTH_ADMIN", "BLUETOOTH_SCAN", "BLUETOOTH_PRIVILEGED", "ACCESS_FINE_LOCATION")) {
            assertFalse(no, "android.permission.$no" in asked)
        }
        val exported = info.receivers.orEmpty().filter { it.exported && it.name.startsWith("net.cativa") }.map { it.name }
        assertEquals(listOf("net.cativa.apps.hifi_bridge.widget.LinkEvents"), exported)
    }

    private fun contrast(a: Int, b: Int): Double {
        val x = android.graphics.Color.luminance(a) + 0.05
        val y = android.graphics.Color.luminance(b) + 0.05
        return (if (x > y) x / y else y / x).toDouble()
    }

    private fun picture(kind: Kind, widthDp: Int, heightDp: Int, file: String, face: Face = Face(null, Snapshot(), false, now)) {
        val density = context.resources.displayMetrics.density
        val w = (widthDp * density).toInt()
        val h = (heightDp * density).toInt()
        val parent = FrameLayout(context)
        val remote = if (kind == Kind.LINK) Link.render(context, 7)
        else Widgets.render(context, kind, 7, face)
        val view = remote.apply(context, parent)
        parent.addView(view, FrameLayout.LayoutParams(w, h))
        parent.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY))
        parent.layout(0, 0, w, h)
        val bt = view.findViewById<ImageButton>(R.id.bt)
        assertFalse(bt.contentDescription.isNullOrEmpty())
        val side = view.findViewById<View>(R.id.bt_side)
        assertTrue("$file target", side.width >= 48 * density - 1 && side.height >= 48 * density - 1)
        val text = view.findViewById<TextView>(R.id.bt_caption)
        assertEquals("$file cut: ${text.text}", 0, text.layout.getEllipsisCount(0))
        assertTrue("$file clipped", text.bottom <= (text.parent as View).height && text.height >= text.lineHeight)
        view.findViewById<TextView>(R.id.caption)?.let { assertEquals("$file cut: ${it.text}", 0, it.layout.getEllipsisCount(0)) }
        val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        parent.draw(Canvas(bitmap))
        // The icon must be visible on its button: some pixel inside it stands out from the button's fill.
        val box = android.graphics.Rect(0, 0, bt.width, bt.height)
        (parent as ViewGroup).offsetDescendantRectToMyCoords(bt, box)
        val fill = bitmap.getPixel(box.centerX(), box.top + bt.paddingTop / 2)
        val strongest = (box.left + bt.paddingLeft until box.right - bt.paddingRight).maxOf { x ->
            (box.top + bt.paddingTop until box.bottom - bt.paddingBottom).maxOf { y -> contrast(bitmap.getPixel(x, y), fill) }
        }
        assertTrue("$file icon contrast $strongest", strongest >= 3.0)
        val out = File("../../screenshots/widgets").apply { mkdirs() }
        File(out, "$file.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun playbackHalfCaptionsFitInBothLanguages() {
        choose()
        context.getSharedPreferences("widgets", 0).edit().putString("link:state", "DISCONNECTED").putLong("link:at", now).commit()
        val bridge = WidgetBridge("1", "Kitchen", "127.0.0.1", 1, "system", "", null, "b1", "t", null)
        val fresh = Snapshot(now, "ready", true, null, null)
        for (language in listOf("en", "de")) {
            RuntimeEnvironment.setQualifiers("+$language-notnight-xhdpi")
            val faces = listOf(
                "allowed" to Face(bridge, fresh, false, now),
                "blocked" to Face(bridge, fresh.copy(audioAllowed = false), false, now),
                "waiting" to Face(bridge, fresh, true, now),
                "stale" to Face(bridge, fresh.copy(at = 1), false, now),
                "signedout" to Face(bridge.copy(token = null), fresh, false, now),
                "nobridge" to Face(null, Snapshot(), false, now),
            )
            for ((name, face) in faces) picture(Kind.COMBO, 110, 56, "bt2x1-play-$name-$language", face)
        }
    }

    @Test
    fun everyStateFitsBothSizesInBothLanguages() {
        choose()
        for ((language, mode) in listOf("en" to "notnight", "de" to "night")) {
            RuntimeEnvironment.setQualifiers("+$language-$mode-xhdpi")
            for (state in LinkState.entries) {
                phone.sdkFull = 3_700_000; phone.permission = true
                context.getSharedPreferences("widgets", 0).edit().putString("link:state", state.name)
                    .putLong("link:at", now).remove("link:failed_at").commit()
                when (state) {
                    LinkState.UNSUPPORTED -> phone.sdkFull = 3_600_000
                    LinkState.NO_PERMISSION -> phone.permission = false
                    LinkState.NOT_SET_UP -> context.getSharedPreferences("widgets", 0).edit().remove("link:address").commit()
                    else -> choose().also {
                        context.getSharedPreferences("widgets", 0).edit().putString("link:state", state.name).putLong("link:at", now).commit()
                    }
                }
                val name = "${state.name.lowercase()}-$language"
                picture(Kind.LINK, 72, 84, "bt1x1-$name")
                picture(Kind.COMBO, 110, 56, "bt2x1-$name")
                if (state == LinkState.NOT_SET_UP) choose()
            }
        }
    }
}
