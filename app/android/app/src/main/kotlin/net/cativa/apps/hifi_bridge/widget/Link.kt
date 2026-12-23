package net.cativa.apps.hifi_bridge.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.bluetooth.BluetoothProfile
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.RemoteViews
import java.util.concurrent.atomic.AtomicBoolean
import net.cativa.apps.hifi_bridge.R

/**
 * THIS phone's Bluetooth link to one paired device the user picked. Independent of the bridge API: no network,
 * no token, no playback permission. Nothing here switches Bluetooth on or off, pairs or unpairs.
 */
enum class LinkState(val caption: Int, val icon: Int) {
    UNSUPPORTED(R.string.bt_settings, R.drawable.ic_settings),
    NOT_SET_UP(R.string.bt_set_up, R.drawable.ic_settings),
    NO_PERMISSION(R.string.bt_allow, R.drawable.ic_warning),
    GONE(R.string.bt_set_up, R.drawable.ic_warning),
    BT_OFF(R.string.bt_off, R.drawable.ic_warning),
    DISCONNECTED(R.string.bt_disconnected, R.drawable.ic_link_off),
    CONNECTING(R.string.bt_connecting, R.drawable.ic_hourglass),
    CONNECTED(R.string.bt_connected, R.drawable.ic_link),
    DISCONNECTING(R.string.bt_disconnecting, R.drawable.ic_hourglass),
    UNKNOWN(R.string.bt_check, R.drawable.ic_warning),
}

/** [name] is what the phone calls it (alias first); [original] the name the device sends, if the alias differs. */
data class Device(val address: String, val name: String, val original: String = "")

data class Shown(val state: LinkState, val failed: Boolean = false, val name: String = "")

object Link {
    /** BluetoothDevice.connect()/disconnect() are public from SDK 37.0 (Build.VERSION.SDK_INT_FULL). */
    const val SUPPORTED_FROM = 3_700_000
    const val SET = "net.cativa.apps.hifi_bridge.LINK"
    const val CHECK = "net.cativa.apps.hifi_bridge.LINK_CHECK"
    const val CONNECT = "connect"
    private const val SUCCESS = 0 // BluetoothStatusCodes.SUCCESS
    private const val BUDGET_MS = 6_000L // a tap's broadcast may run about 10 s
    private const val STEP_MS = 500L
    private const val PENDING_MS = 20_000L
    private const val FAILED_MS = 60_000L

    // Replaced by tests.
    var bluetooth: (Context) -> PhoneBluetooth = { SystemBluetooth(it.applicationContext) }
    var sleep: (Long) -> Unit = { Thread.sleep(it) }

    private val busy = AtomicBoolean()
    private val order = Any() // reading the state and storing it must not interleave

    private fun prefs(context: Context) = context.getSharedPreferences("widgets", Context.MODE_PRIVATE)

    fun target(context: Context): Device? {
        val p = prefs(context)
        return p.getString("link:address", null)?.let { Device(it, p.getString("link:name", "") ?: "") }
    }

    fun choose(context: Context, device: Device) {
        prefs(context).edit().putString("link:address", device.address).putString("link:name", device.name)
            .remove("link:state").remove("link:at").remove("link:failed_at").apply()
    }

    /** What is true right now. Never acts. */
    fun observe(context: Context, phone: PhoneBluetooth): LinkState {
        if (phone.sdkFull < SUPPORTED_FROM) return LinkState.UNSUPPORTED
        val device = target(context) ?: return LinkState.NOT_SET_UP
        return try {
            when {
                !phone.permitted() -> LinkState.NO_PERMISSION
                !phone.enabled() -> LinkState.BT_OFF
                !phone.bonded(device.address) || !phone.associated(device.address) -> LinkState.GONE
                else -> when (phone.a2dp(device.address)) {
                    BluetoothProfile.STATE_CONNECTED -> LinkState.CONNECTED
                    BluetoothProfile.STATE_CONNECTING -> LinkState.CONNECTING
                    BluetoothProfile.STATE_DISCONNECTING -> LinkState.DISCONNECTING
                    BluetoothProfile.STATE_DISCONNECTED -> LinkState.DISCONNECTED
                    else -> LinkState.UNKNOWN
                }
            }
        } catch (e: SecurityException) {
            LinkState.NO_PERMISSION
        }
    }

    /** What a widget may claim: an old observation is not the current state. */
    fun shown(context: Context): Shown {
        val phone = bluetooth(context)
        if (phone.sdkFull < SUPPORTED_FROM) return Shown(LinkState.UNSUPPORTED)
        val device = target(context) ?: return Shown(LinkState.NOT_SET_UP)
        if (!phone.permitted()) return Shown(LinkState.NO_PERMISSION, name = device.name)
        val p = prefs(context)
        val saved = LinkState.entries.firstOrNull { it.name == p.getString("link:state", null) } ?: LinkState.UNKNOWN
        val age = Widgets.clock() - p.getLong("link:at", 0)
        val pending = saved == LinkState.CONNECTING || saved == LinkState.DISCONNECTING
        val state = if (age > (if (pending) PENDING_MS else STALE_AFTER_MS)) LinkState.UNKNOWN else saved
        return Shown(state, failedLately(context), device.name)
    }

    private fun failedLately(context: Context): Boolean {
        val at = prefs(context).getLong("link:failed_at", 0)
        return at != 0L && Widgets.clock() - at <= FAILED_MS
    }

    private fun save(context: Context, state: LinkState, failedAt: Long = 0) {
        prefs(context).edit().putString("link:state", state.name).putLong("link:at", Widgets.clock())
            .putLong("link:failed_at", failedAt).apply()
        Widgets.redraw(context)
        redraw(context)
    }

    fun refresh(context: Context) {
        if (target(context) == null) return redraw(context)
        if (busy.get()) return redraw(context) // the running tap reports what happens
        bluetooth(context).use { phone ->
            synchronized(order) {
                val state = observe(context, phone)
                // Looking again does not take back "failed" while nothing has changed.
                val p = prefs(context)
                val same = p.getString("link:state", null) == state.name
                save(context, state, if (same && failedLately(context)) p.getLong("link:failed_at", 0) else 0)
            }
        }
    }

    /**
     * [connect] is what the tapped widget offered. The real state is read first: if it already is that, or is
     * changing or unavailable, nothing is sent, so an outdated widget never does the opposite of what it said.
     */
    fun act(context: Context, connect: Boolean) {
        if (!busy.compareAndSet(false, true)) return
        try {
            bluetooth(context).use { phone ->
                val wanted = if (connect) LinkState.CONNECTED else LinkState.DISCONNECTED
                val before = observe(context, phone)
                if (before == wanted || (before != LinkState.CONNECTED && before != LinkState.DISCONNECTED)) {
                    return synchronized(order) { save(context, before) }
                }
                val address = target(context)!!.address
                val underWay = if (connect) LinkState.CONNECTING else LinkState.DISCONNECTING
                synchronized(order) { save(context, underWay) }
                val sent = try {
                    if (connect) phone.connect(address) else phone.disconnect(address)
                } catch (e: Exception) {
                    -1 // refused by the system: the message could name the device, so it goes nowhere
                }
                var after = observe(context, phone)
                var waited = 0L
                // "Sent" is not "done": only the profile state counts.
                while (sent == SUCCESS && after != wanted && waited < BUDGET_MS) {
                    sleep(STEP_MS)
                    waited += STEP_MS
                    after = observe(context, phone)
                }
                synchronized(order) {
                    after = observe(context, phone)
                    // Accepted and still under way is not failed: the system's next event tells.
                    val failed = after != wanted && !(sent == SUCCESS && after == underWay)
                    save(context, after, if (failed) Widgets.clock() else 0)
                }
            }
        } finally {
            busy.set(false)
        }
    }

    // ------------------------------------------------------------ drawing
    private fun broadcast(context: Context, kind: Kind, widget: Int, action: String, connect: Boolean? = null) =
        PendingIntent.getBroadcast(
            context,
            0,
            Intent(context, kind.provider).setAction(action)
                .setData(Uri.parse("hifi-widget://$widget/$action/$connect"))
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget)
                .apply { if (connect != null) putExtra(CONNECT, connect) },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

    private fun activity(context: Context, intent: Intent) =
        PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

    fun paint(context: Context, views: RemoteViews, kind: Kind, widget: Int) {
        val shown = shown(context)
        val caption = context.getString(if (shown.failed) R.string.bt_failed else shown.state.caption)
        views.setImageViewResource(R.id.bt, shown.state.icon)
        views.setInt(
            R.id.bt, "setBackgroundResource",
            if (shown.state == LinkState.CONNECTED) R.drawable.w_button_on else R.drawable.w_button_off,
        )
        views.setTextViewText(R.id.bt_caption, caption)
        val hint = context.getString(
            when (shown.state) {
                LinkState.CONNECTED -> R.string.bt_tap_disconnect
                LinkState.DISCONNECTED -> R.string.bt_tap_connect
                LinkState.UNSUPPORTED, LinkState.BT_OFF -> R.string.bt_tap_settings
                LinkState.NOT_SET_UP, LinkState.NO_PERMISSION, LinkState.GONE -> R.string.bt_tap_set_up
                else -> R.string.w_tap_refresh
            },
        )
        val who = shown.name.ifEmpty { context.getString(R.string.w_app) }
        views.setContentDescription(R.id.bt, "${context.getString(R.string.bt_this_phone, who)}: $caption. $hint")
        val tap = when (shown.state) {
            LinkState.CONNECTED -> broadcast(context, kind, widget, SET, false)
            LinkState.DISCONNECTED -> broadcast(context, kind, widget, SET, true)
            LinkState.UNSUPPORTED, LinkState.BT_OFF -> activity(context, Intent(Settings.ACTION_BLUETOOTH_SETTINGS))
            LinkState.NOT_SET_UP, LinkState.NO_PERMISSION, LinkState.GONE ->
                activity(context, Intent(context, BluetoothSetupActivity::class.java))
            else -> broadcast(context, kind, widget, CHECK)
        }
        views.setOnClickPendingIntent(R.id.bt, tap)
        views.setOnClickPendingIntent(R.id.bt_side, tap)
    }

    /** The one-cell widgets; the two-cell ones are drawn with their playback half by [Widgets]. */
    fun redraw(context: Context) {
        val manager = AppWidgetManager.getInstance(context)
        for (widget in manager.getAppWidgetIds(ComponentName(context, Kind.LINK.provider))) {
            manager.updateAppWidget(widget, render(context, widget))
        }
    }

    fun render(context: Context, widget: Int): RemoteViews {
        val views = RemoteViews(context.packageName, Kind.LINK.layout)
        Palette.apply(context, views, Kind.LINK, playing = false, linked = shown(context).state == LinkState.CONNECTED)
        paint(context, views, Kind.LINK, widget)
        return views
    }
}
