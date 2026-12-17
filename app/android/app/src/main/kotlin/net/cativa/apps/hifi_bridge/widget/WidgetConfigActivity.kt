package net.cativa.apps.hifi_bridge.widget

import android.app.Activity
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.os.Bundle
import android.widget.ArrayAdapter
import android.widget.ListView
import android.widget.TextView
import net.cativa.apps.hifi_bridge.R

/** Chooses the bridge of one widget. Shows names only. */
class WidgetConfigActivity : Activity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val widget = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0)
        val result = Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget)
        setResult(RESULT_CANCELED, result)
        // Exported for the launcher: only widgets of this app can be changed.
        val info = AppWidgetManager.getInstance(this).getAppWidgetInfo(widget)
        if (info?.provider?.packageName != packageName) return finish()

        setTitle(R.string.w_choose)
        val store = Widgets.store(applicationContext)
        val bridges = store.bridges()
        if (bridges.isEmpty()) {
            setContentView(TextView(this).apply {
                setText(R.string.w_none)
                setPadding(48, 48, 48, 48)
            })
            return
        }
        val list = ListView(this)
        list.fitsSystemWindows = true
        list.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, bridges.map { it.name })
        list.setOnItemClickListener { _, _, position, _ ->
            val id = bridges[position].id
            store.assign(widget, id)
            val app = applicationContext
            Widgets.redraw(app, id)
            Widgets.executor.execute { Widgets.refresh(app, id) }
            setResult(RESULT_OK, result)
            finish()
        }
        setContentView(list)
    }
}
