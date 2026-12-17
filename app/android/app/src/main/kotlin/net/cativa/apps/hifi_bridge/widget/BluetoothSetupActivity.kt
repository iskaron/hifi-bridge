package net.cativa.apps.hifi_bridge.widget

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.TextView
import net.cativa.apps.hifi_bridge.R

/**
 * One-time choice of the paired device the Bluetooth button controls, confirmed here and again by Android
 * (Companion Device Manager). Without that nothing is connected or disconnected.
 */
class BluetoothSetupActivity : Activity() {
    private var chosen: Device? = null
    private var finished = false
    private var refused = false
    private var connected = emptySet<String>()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        setTitle(R.string.bt_title)
        state?.getString("address")?.let { chosen = Device(it, state.getString("name", ""), state.getString("original", "")) }
        refused = state?.getBoolean("refused") == true
        val widget = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0)
        if (widget != 0) {
            // Exported for the launcher: only widgets of this app.
            val info = AppWidgetManager.getInstance(this).getAppWidgetInfo(widget)
            if (info?.provider?.packageName != packageName) return finish()
            setResult(RESULT_OK, Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget))
        }
        val phone = Link.bluetooth(this)
        if (phone.sdkFull >= Link.SUPPORTED_FROM && !phone.permitted() && state == null) {
            requestPermissions(arrayOf(Manifest.permission.BLUETOOTH_CONNECT), 1)
        }
    }

    override fun onResume() {
        super.onResume()
        if (isFinishing) return
        show()
        readConnected()
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        chosen?.let {
            out.putString("address", it.address)
            out.putString("name", it.name)
            out.putString("original", it.original)
        }
        out.putBoolean("refused", refused)
    }

    /** Marks the device playing right now, so it can be told apart; the list does not wait for it. */
    private fun readConnected() {
        val app = applicationContext
        Widgets.executor.execute {
            val now = runCatching {
                Link.bluetooth(app).use { if (it.sdkFull >= Link.SUPPORTED_FROM && it.permitted() && it.enabled()) it.connected() else emptySet() }
            }.getOrDefault(emptySet())
            runOnUiThread {
                if (now != connected && !isDestroyed) {
                    connected = now
                    show()
                }
            }
        }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<out String>, results: IntArray) {
        show()
        readConnected()
    }

    private fun message(text: Int, settings: String? = null, retry: Boolean = false) {
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            fitsSystemWindows = true
            setPadding(48, 48, 48, 48)
        }
        column.addView(TextView(this).apply { setText(text) })
        if (retry) {
            column.addView(Button(this).apply {
                setText(R.string.bt_retry)
                setOnClickListener {
                    refused = false
                    show()
                }
            })
        }
        if (settings != null) {
            column.addView(Button(this).apply {
                setText(R.string.bt_open_settings)
                setOnClickListener { startActivity(Intent(settings)) }
            })
        }
        setContentView(column)
    }

    private fun show() {
        if (finished) return
        val phone = Link.bluetooth(this)
        when {
            phone.sdkFull < Link.SUPPORTED_FROM -> message(R.string.bt_unsupported, Settings.ACTION_BLUETOOTH_SETTINGS)
            !phone.permitted() -> message(R.string.bt_no_permission, Settings.ACTION_SETTINGS)
            !phone.enabled() -> message(R.string.bt_turn_on, Settings.ACTION_BLUETOOTH_SETTINGS)
            refused -> message(R.string.bt_not_associated, Settings.ACTION_BLUETOOTH_SETTINGS, retry = true)
            else -> {
                val devices = phone.devices()
                    .sortedWith(compareBy({ it.address !in connected }, { title(it).lowercase() }, { it.address }))
                if (devices.isEmpty()) return message(R.string.bt_none, Settings.ACTION_BLUETOOTH_SETTINGS)
                val list = ListView(this)
                list.fitsSystemWindows = true
                list.addHeaderView(TextView(this).apply {
                    setText(R.string.bt_pick)
                    setPadding(48, 48, 48, 24)
                }, null, false)
                val shared = devices.groupingBy { title(it) }.eachCount()
                list.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, devices.map { label(it, shared[title(it)]!! > 1) })
                list.setOnItemClickListener { _, _, position, _ -> confirm(devices[position - list.headerViewsCount]) }
                setContentView(list)
            }
        }
    }

    private fun title(device: Device) = device.name.ifEmpty { getString(R.string.bt_unnamed) }

    /** Alias, then the device's own name if different; the address where names cannot tell devices apart. */
    private fun label(device: Device, ambiguous: Boolean): String = buildList {
        add(title(device))
        if (device.original.isNotEmpty()) add(getString(R.string.bt_original, device.original))
        if (ambiguous || device.name.isEmpty()) add(device.address)
        if (device.address in connected) add(getString(R.string.bt_playing_now))
    }.joinToString("\n")

    private fun confirm(chosenDevice: Device) {
        // The widget's description needs a name even for a nameless device.
        val device = if (chosenDevice.name.isEmpty()) chosenDevice.copy(name = chosenDevice.address) else chosenDevice
        AlertDialog.Builder(this)
            .setMessage(getString(R.string.bt_confirm, device.name) + "\n\n" + device.address)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(android.R.string.ok) { _, _ ->
                chosen = device
                Link.bluetooth(this).associate(this, device.address) { if (it) done() else refuse() }
            }
            .show()
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        // The system's dialog closed; the association itself is the proof.
        val device = chosen ?: return
        if (resultCode == RESULT_OK && Link.bluetooth(this).associated(device.address)) done()
        else if (resultCode != RESULT_OK) refuse()
    }

    private fun refuse() {
        if (finished) return
        refused = true
        show()
    }

    private fun done() {
        val device = chosen ?: return
        if (finished) return
        finished = true
        val app = applicationContext
        Link.choose(app, device)
        Widgets.redraw(app)
        Link.redraw(app)
        Widgets.executor.execute { Link.refresh(app) }
        finish()
    }
}
