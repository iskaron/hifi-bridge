package net.cativa.apps.hifi_bridge.widget

import org.json.JSONArray
import org.json.JSONObject

private fun JSONObject.text(key: String): String? =
    if (isNull(key)) null else optString(key).ifEmpty { null }

/** One bridge as the app published it. [token] is the reduced widget token. */
data class WidgetBridge(
    val id: String,
    val name: String,
    val host: String,
    val port: Int,
    val pinKind: String,
    val pinSha256: String,
    val caPem: String?,
    val bridgeId: String?,
    val token: String?,
    val authorization: String?,
) {
    companion object {
        fun parse(json: String): List<WidgetBridge> {
            val list = JSONArray(json)
            return (0 until list.length()).map { i ->
                val j = list.getJSONObject(i)
                WidgetBridge(
                    j.getString("id"), j.getString("name"), j.getString("host"), j.getInt("port"),
                    j.getString("pinKind"), j.optString("pinSha256"), j.text("caPem"), j.text("bridgeId"),
                    j.text("token"), j.text("authorization"),
                )
            }
        }
    }
}

enum class Problem { NONE, OFFLINE, SIGNED_OUT, PROXY, CERTIFICATE, REFUSED }

/** The last thing the bridge said, and what went wrong since. Never a guess. */
data class Snapshot(
    val at: Long = 0,
    val headline: String? = null,
    val audioAllowed: Boolean? = null,
    val nowPlaying: String? = null,
    val connectedDevice: String? = null,
    val problem: Problem = Problem.NONE,
) {
    fun toJson(): String = JSONObject()
        .put("at", at).put("headline", headline).put("audioAllowed", audioAllowed)
        .put("nowPlaying", nowPlaying).put("connectedDevice", connectedDevice).put("problem", problem.name)
        .toString()

    companion object {
        fun parse(json: String): Snapshot {
            val j = JSONObject(json)
            return Snapshot(
                j.optLong("at"), j.text("headline"),
                if (j.isNull("audioAllowed")) null else j.getBoolean("audioAllowed"),
                j.text("nowPlaying"), j.text("connectedDevice"),
                Problem.entries.firstOrNull { it.name == j.optString("problem") } ?: Problem.NONE,
            )
        }

        /** `/api/v1/status`. */
        fun fromStatus(j: JSONObject, at: Long) = Snapshot(
            at, j.getString("headline"),
            if (j.isNull("audio_allowed")) null else j.getBoolean("audio_allowed"),
            j.text("now_playing"), j.optJSONObject("connected_device")?.text("name"),
        )
    }
}

/** Android refreshes widgets every 30 minutes at best; older than this is stale. */
const val STALE_AFTER_MS = 35 * 60 * 1000L

enum class Toggle { ALLOWED, BLOCKED, UNKNOWN, PENDING }

/** What a widget shows. */
data class Face(
    val bridge: WidgetBridge?,
    val snapshot: Snapshot,
    val pending: Boolean,
    val now: Long,
) {
    val removed get() = bridge == null
    val signedOut get() = bridge != null && (bridge.token == null || snapshot.problem == Problem.SIGNED_OUT)
    val stale get() = snapshot.at == 0L || now - snapshot.at > STALE_AFTER_MS
    val toggle
        get() = when {
            pending -> Toggle.PENDING
            removed || signedOut || snapshot.audioAllowed == null -> Toggle.UNKNOWN
            snapshot.audioAllowed -> Toggle.ALLOWED
            else -> Toggle.BLOCKED
        }

    /** The state looks current: no error since and not too old. */
    val fresh get() = !removed && !signedOut && !stale && snapshot.problem == Problem.NONE

    /**
     * The value a tap would set, or null when the tap must not switch anything. Only a fresh, known state can be
     * switched; otherwise the tap just refreshes.
     */
    val wanted: Boolean? get() = if (fresh && !pending) snapshot.audioAllowed?.not() else null
}
