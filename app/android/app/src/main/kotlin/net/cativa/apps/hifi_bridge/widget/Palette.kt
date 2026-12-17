package net.cativa.apps.hifi_bridge.widget

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.os.Build
import android.widget.RemoteViews
import androidx.annotation.RequiresApi
import net.cativa.apps.hifi_bridge.R
import org.json.JSONObject

/** The colours of the app's theme: (when the phone is light, when it is dark). */
class Palette private constructor(private val colours: Map<String, Pair<Int, Int>>) {

    private fun of(name: String) = colours.getValue(name)

    @RequiresApi(31)
    fun paint(views: RemoteViews, kind: Kind, on: Boolean, linked: Boolean) {
        fun tint(id: Int, name: String) = views.setColorStateList(
            id, "setBackgroundTintList",
            ColorStateList.valueOf(of(name).first), ColorStateList.valueOf(of(name).second),
        )
        fun colour(id: Int, method: String, name: String) =
            views.setColorInt(id, method, of(name).first, of(name).second)
        tint(android.R.id.background, "surface")
        if (kind == Kind.LINK || kind == Kind.COMBO) {
            tint(R.id.bt, if (linked) "accent" else "line")
            colour(R.id.bt, "setColorFilter", if (linked) "accent-ink" else "ink")
            colour(R.id.bt_caption, "setTextColor", "ink")
            if (kind == Kind.LINK) return
        }
        tint(R.id.toggle, if (on) "accent" else "line")
        colour(R.id.toggle, "setColorFilter", if (on) "accent-ink" else "ink")
        if (kind == Kind.PLAYBACK || kind == Kind.COMBO) {
            colour(R.id.caption, "setTextColor", "ink")
            return
        }
        colour(R.id.name, "setTextColor", "ink")
        colour(R.id.status, "setTextColor", "muted")
        colour(R.id.refresh, "setColorFilter", "ink")
        if (kind == Kind.NOW) {
            colour(R.id.title, "setTextColor", "ink")
            colour(R.id.phone, "setTextColor", "muted")
        }
    }

    companion object {
        /** Android 12 can recolour a widget; older versions keep the built-in Spectrum resources. */
        fun apply(context: Context, views: RemoteViews, kind: Kind, playing: Boolean, linked: Boolean) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
            val kept = context.getSharedPreferences("widgets", Context.MODE_PRIVATE).getString("theme", null) ?: return
            parse(kept)?.paint(views, kind, playing, linked)
        }

        private val NAMES = listOf("surface", "ink", "muted", "accent", "accent-ink", "line")
        private val HEX = Regex("#[0-9a-fA-F]{6}")

        fun parse(json: String): Palette? = try {
            val j = JSONObject(json)
            fun mode(name: String) = j.getJSONObject(name).let { o ->
                NAMES.associateWith { key -> Color.parseColor(o.getString(key).also { require(HEX.matches(it)) }) }
            }
            val light = mode("light")
            val dark = mode("dark")
            val (day, night) = when (j.getString("mode")) {
                "light" -> light to light
                "dark" -> dark to dark
                else -> light to dark
            }
            Palette(NAMES.associateWith { day.getValue(it) to night.getValue(it) })
        } catch (e: Exception) {
            null
        }
    }
}
