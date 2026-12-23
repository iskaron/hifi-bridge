package net.cativa.apps.hifi_bridge.widget

import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.bluetooth.BluetoothA2dp
import android.bluetooth.BluetoothDevice
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/** Runs a Bluetooth call off the main thread, inside the broadcast. */
private fun BroadcastReceiver.work(run: () -> Unit) {
    val pending = goAsync()
    Widgets.executor.execute {
        try {
            run()
        } finally {
            pending?.finish()
        }
    }
}

/** A tap on a Bluetooth button. */
internal fun BroadcastReceiver.linkTap(context: Context, intent: Intent): Boolean {
    val app = context.applicationContext
    when (intent.action) {
        Link.SET -> if (intent.hasExtra(Link.CONNECT)) {
            val connect = intent.getBooleanExtra(Link.CONNECT, false)
            work { Link.act(app, connect) }
        }
        Link.CHECK -> work { Link.refresh(app) }
        else -> return false
    }
    return true
}

class LinkWidget : AppWidgetProvider() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!linkTap(context, intent)) super.onReceive(context, intent)
    }

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val app = context.applicationContext
        Link.redraw(app)
        work { Link.refresh(app) }
    }
}

/**
 * The system's connection changes. The content is not trusted or used: it only triggers reading the chosen
 * device's real state again.
 */
class LinkEvents : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        if (intent.action !in ACTIONS || Link.target(app) == null) return
        work { Link.refresh(app) }
    }

    private companion object {
        val ACTIONS = setOf(
            BluetoothA2dp.ACTION_CONNECTION_STATE_CHANGED,
            BluetoothDevice.ACTION_ACL_CONNECTED,
            BluetoothDevice.ACTION_ACL_DISCONNECTED,
        )
    }
}
