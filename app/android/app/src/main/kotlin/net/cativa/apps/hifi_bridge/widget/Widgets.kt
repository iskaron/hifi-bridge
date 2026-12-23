package net.cativa.apps.hifi_bridge.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.text.format.DateFormat
import android.widget.RemoteViews
import net.cativa.apps.hifi_bridge.MainActivity
import net.cativa.apps.hifi_bridge.R
import org.json.JSONObject
import java.util.Date
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

enum class Kind(val layout: Int, val provider: Class<out AppWidgetProvider>) {
    PLAYBACK(R.layout.widget_playback, PlaybackWidget::class.java),
    STATUS(R.layout.widget_status, StatusWidget::class.java),
    NOW(R.layout.widget_now, NowPlayingWidget::class.java),
    COMBO(R.layout.widget_combo, ComboWidget::class.java),
    LINK(R.layout.widget_link, LinkWidget::class.java), // no bridge: drawn by Link.redraw
}

/**
 * Widget logic. Network work happens only for a tap, the system's periodic update (30 minutes) or a new
 * configuration, inside the broadcast's time limit: no service, no alarms, nothing keeps running.
 */
object Widgets {
    const val TOGGLE = "net.cativa.apps.hifi_bridge.TOGGLE"
    const val REFRESH = "net.cativa.apps.hifi_bridge.REFRESH"
    const val ALLOWED = "allowed"

    // Replaced by tests.
    var vault: () -> Vault = { KeystoreVault() }
    var executor: ExecutorService = Executors.newFixedThreadPool(4)
    var clock: () -> Long = System::currentTimeMillis

    fun store(context: Context) = WidgetStore(context, vault())

    // Requests may answer out of order: the latest one asked per bridge counts.
    private val latest = HashMap<String, Long>()

    private fun ask(id: String): Long = synchronized(latest) {
        ((latest[id] ?: 0L) + 1).also { latest[id] = it }
    }

    private fun ids(context: Context, kind: Kind): IntArray =
        AppWidgetManager.getInstance(context).getAppWidgetIds(ComponentName(context, kind.provider))

    fun publish(context: Context, json: String) {
        val store = store(context)
        val before = store.bridges()
        store.publish(json)
        redraw(context)
        // Fetch for new or changed access only; the app sends its own snapshots.
        val changed = store.bridges().filter { it.token != null && it !in before }.map { it.id }.toSet()
        if (changed.isNotEmpty()) executor.execute { changed.forEach { refresh(context, it) } }
    }

    /** The app, in the foreground, hands on what the bridge just said. */
    fun snapshot(context: Context, json: String) {
        val j = JSONObject(json)
        val id = j.getString("id")
        val store = store(context)
        if (store.bridges().none { it.id == id }) return
        synchronized(latest) {
            ask(id) // newer than anything still under way
            store.save(id, Snapshot.parse(json))
        }
        redraw(context, id)
    }

    /** The app's theme. Colours only, checked before they are kept; an unusable palette changes nothing. */
    fun theme(context: Context, json: String) {
        if (Palette.parse(json) == null) return
        context.getSharedPreferences("widgets", Context.MODE_PRIVATE).edit().putString("theme", json).apply()
        redraw(context)
    }

    fun redraw(context: Context, bridge: String? = null, pending: Boolean = false) {
        val store = store(context)
        val bridges = store.bridges()
        val manager = AppWidgetManager.getInstance(context)
        for (kind in Kind.entries - Kind.LINK) {
            for (widget in ids(context, kind)) {
                val id = store.bridgeOf(widget)
                    ?: bridges.singleOrNull()?.takeIf { kind == Kind.COMBO }?.id?.also { store.assign(widget, it) }
                if (bridge != null && id != bridge) continue
                val face = Face(
                    bridges.firstOrNull { it.id == id },
                    id?.let { store.snapshot(it) } ?: Snapshot(),
                    pending,
                    clock(),
                )
                manager.updateAppWidget(widget, render(context, kind, widget, face))
            }
        }
    }

    /** One request, then draws what the bridge answered, or the old state marked with what went wrong. */
    fun refresh(context: Context, id: String, allowed: Boolean? = null) {
        val store = store(context)
        val bridge = store.bridges().firstOrNull { it.id == id } ?: return redraw(context, id)
        val ticket = ask(id)
        val result = try {
            val client = BridgeClient(bridge, clock)
            if (allowed == null) client.status() else client.setAudio(allowed)
        } catch (e: BridgeError) {
            store.snapshot(id).copy(problem = e.problem)
        }
        val overtaken = synchronized(latest) {
            when {
                // Signed out, signed in again or moved meanwhile: this answer belongs to the old access.
                store.bridges().firstOrNull { it.id == id } != bridge -> false
                latest[id] == ticket -> false.also { store.save(id, result) }
                else -> true
            }
        }
        // A switch may have been carried out after the newer answer was given: look once more.
        if (overtaken && allowed != null) return refresh(context, id)
        redraw(context, id)
    }

    private fun action(context: Context, kind: Kind, widget: Int, action: String, allowed: Boolean? = null) =
        PendingIntent.getBroadcast(
            context,
            0,
            Intent(context, kind.provider).setAction(action)
                .setData(Uri.parse("hifi-widget://$widget/$action/$allowed"))
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget)
                .apply { if (allowed != null) putExtra(ALLOWED, allowed) },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

    private fun openApp(context: Context) = PendingIntent.getActivity(
        context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
    )

    private fun choose(context: Context, widget: Int) = PendingIntent.getActivity(
        context,
        0,
        Intent(context, WidgetConfigActivity::class.java)
            .setData(Uri.parse("hifi-widget://$widget/choose"))
            .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun headline(context: Context, headline: String?): String {
        if (headline == null) return context.getString(R.string.w_unknown)
        val id = context.resources.getIdentifier("h_$headline", "string", context.packageName)
        return if (id == 0) headline else context.getString(id)
    }

    /** "Ready · 14:03", or what is wrong and how old the shown state is. */
    fun statusLine(context: Context, face: Face): String {
        if (face.removed) return context.getString(R.string.w_removed)
        if (face.signedOut) return context.getString(R.string.w_signed_out)
        if (face.pending) return context.getString(R.string.w_pending)
        val s = face.snapshot
        val time = if (s.at == 0L) null else DateFormat.getTimeFormat(context).format(Date(s.at))
        val problem = when (s.problem) {
            Problem.OFFLINE -> R.string.w_offline
            Problem.CERTIFICATE -> R.string.w_certificate
            Problem.PROXY -> R.string.w_proxy
            Problem.REFUSED -> R.string.w_refused
            else -> if (face.stale) R.string.w_stale else null
        }
        val what = if (problem == null) headline(context, s.headline) else context.getString(problem)
        return if (time == null) what else "$what · $time"
    }

    fun render(context: Context, kind: Kind, widget: Int, face: Face): RemoteViews {
        val views = RemoteViews(context.packageName, kind.layout)
        val linked = kind == Kind.COMBO && Link.shown(context).state == LinkState.CONNECTED
        Palette.apply(context, views, kind, face.fresh && face.toggle == Toggle.ALLOWED, linked)
        if (kind == Kind.COMBO) Link.paint(context, views, kind, widget)
        val toggle = face.toggle
        views.setImageViewResource(
            R.id.toggle,
            when {
                toggle == Toggle.PENDING -> R.drawable.ic_hourglass
                !face.fresh -> R.drawable.ic_warning
                toggle == Toggle.ALLOWED -> R.drawable.ic_volume_on
                toggle == Toggle.BLOCKED -> R.drawable.ic_volume_off
                else -> R.drawable.ic_warning
            },
        )
        views.setInt(
            R.id.toggle,
            "setBackgroundResource",
            if (face.fresh && toggle == Toggle.ALLOWED) R.drawable.w_button_on else R.drawable.w_button_off,
        )
        // An old permission is not the current one: shown only while fresh.
        val permission = context.getString(
            when (if (toggle == Toggle.PENDING || face.fresh) toggle else Toggle.UNKNOWN) {
                Toggle.ALLOWED -> R.string.w_allowed
                Toggle.BLOCKED -> R.string.w_blocked
                Toggle.PENDING -> R.string.w_pending
                Toggle.UNKNOWN -> R.string.w_unknown
            },
        )
        val name = face.bridge?.name ?: context.getString(R.string.w_app)
        val wanted = face.wanted
        val hint = context.getString(
            when (wanted) {
                true -> R.string.w_tap_allow
                false -> R.string.w_tap_block
                null -> R.string.w_tap_refresh
            },
        )
        views.setContentDescription(R.id.toggle, "$name: $permission, ${statusLine(context, face)}. $hint")
        val tap = when {
            face.removed -> choose(context, widget)
            face.signedOut -> openApp(context)
            wanted == null -> action(context, kind, widget, REFRESH)
            else -> action(context, kind, widget, TOGGLE, wanted)
        }
        views.setOnClickPendingIntent(R.id.toggle, tap)
        // The two-cell buttons are smaller than a finger: their whole half is the target.
        if (kind == Kind.COMBO) views.setOnClickPendingIntent(R.id.play_side, tap)

        if (kind == Kind.COMBO) {
            // Half of two cells: one short word, the full sentence is the button's description.
            views.setTextViewText(
                R.id.caption,
                when {
                    face.removed -> context.getString(R.string.w_short_choose)
                    face.signedOut -> context.getString(R.string.w_short_sign_in)
                    toggle == Toggle.PENDING -> context.getString(R.string.bt_connecting)
                    face.fresh -> permission
                    else -> context.getString(R.string.bt_check)
                },
            )
            return views
        }
        if (kind == Kind.PLAYBACK) {
            // One cell: the permission, and whether it can be believed.
            views.setTextViewText(
                R.id.caption,
                if (face.fresh) permission else statusLine(context, face).substringBefore(" · "),
            )
            return views
        }
        views.setTextViewText(R.id.name, name)
        views.setTextViewText(R.id.status, statusLine(context, face))
        views.setOnClickPendingIntent(R.id.root, if (face.removed) choose(context, widget) else openApp(context))
        views.setOnClickPendingIntent(R.id.refresh, action(context, kind, widget, REFRESH))
        if (kind == Kind.NOW) {
            val s = face.snapshot
            val show = !face.removed && !face.signedOut
            // An old title is not "now": it is only shown while the state is fresh.
            views.setTextViewText(
                R.id.title,
                if (show && face.fresh) s.nowPlaying ?: context.getString(R.string.w_nothing) else "—",
            )
            val phone = s.connectedDevice ?: context.getString(R.string.w_no_phone)
            val line = if (face.fresh) "$permission · $phone" else permission
            views.setTextViewText(R.id.phone, if (show) line else "")
        }
        return views
    }
}

abstract class BridgeWidget(private val kind: Kind) : AppWidgetProvider() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action
        if (action != Widgets.TOGGLE && action != Widgets.REFRESH) return super.onReceive(context, intent)
        val widget = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0)
        val app = context.applicationContext
        val id = Widgets.store(app).bridgeOf(widget) ?: return
        var allowed = if (action == Widgets.TOGGLE && intent.hasExtra(Widgets.ALLOWED)) {
            intent.getBooleanExtra(Widgets.ALLOWED, false)
        } else {
            null
        }
        if (allowed != null) {
            // The button may have been drawn when the state was still fresh. Then it only looks again.
            val store = Widgets.store(app)
            val face = Face(store.bridges().firstOrNull { it.id == id }, store.snapshot(id), false, Widgets.clock())
            if (face.wanted != allowed) allowed = null
        }
        Widgets.redraw(app, id, pending = true)
        work(listOf(id), app, allowed)
    }

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val app = context.applicationContext
        Widgets.redraw(app)
        val store = Widgets.store(app)
        work(ids.toList().mapNotNull { store.bridgeOf(it) }.distinct(), app, null, alsoOnUpdate)
    }

    override fun onDeleted(context: Context, ids: IntArray) {
        val store = Widgets.store(context.applicationContext)
        ids.forEach { store.forget(it) }
    }

    /** More to do on an update, inside the same broadcast (which can be kept open only once). */
    protected open val alsoOnUpdate: ((Context) -> Unit)? = null

    private fun work(bridges: List<String>, context: Context, allowed: Boolean?, then: ((Context) -> Unit)? = null) {
        if (bridges.isEmpty() && then == null) return
        val pending = goAsync()
        Widgets.executor.execute {
            try {
                // This phone's own link first: it is quick and needs no network.
                then?.invoke(context)
                bridges.forEach { Widgets.refresh(context, it, allowed) }
            } finally {
                pending?.finish()
            }
        }
    }
}

class PlaybackWidget : BridgeWidget(Kind.PLAYBACK)

/** Playback permission of a bridge (left) and this phone's Bluetooth link (right); each works without the other. */
class ComboWidget : BridgeWidget(Kind.COMBO) {
    override fun onReceive(context: Context, intent: Intent) {
        if (!linkTap(context, intent)) super.onReceive(context, intent)
    }

    override val alsoOnUpdate: (Context) -> Unit = { Link.refresh(it) }
}

class StatusWidget : BridgeWidget(Kind.STATUS)

class NowPlayingWidget : BridgeWidget(Kind.NOW)
