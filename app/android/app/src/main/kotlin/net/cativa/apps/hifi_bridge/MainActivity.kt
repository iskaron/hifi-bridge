package net.cativa.apps.hifi_bridge

import android.content.Intent
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import net.cativa.apps.hifi_bridge.widget.Widgets

class MainActivity : FlutterActivity() {
    private val files by lazy { FileActions(this) }

    @Deprecated("the Flutter activity still delivers document results here")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (!files.onActivityResult(requestCode, resultCode, data)) {
            @Suppress("DEPRECATION")
            super.onActivityResult(requestCode, resultCode, data)
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        FileActions.sweep(applicationContext)                 // a picked file never outlives the app's last run
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "net.cativa.apps.hifi_bridge/files")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "pick" -> files.pick(
                        (call.argument<List<String>>("types") ?: emptyList()),
                        call.argument<Number>("maxBytes")?.toLong() ?: 0L,
                        result,
                    )
                    "save" -> files.save(
                        call.argument<String>("name") ?: "file",
                        call.argument<String>("mime") ?: "",
                        call.argument<String>("text") ?: "",
                        result,
                    )
                    "discard" -> result.success(files.discard(call.argument<String>("path") ?: ""))
                    else -> result.notImplemented()
                }
            }
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "net.cativa.apps.hifi_bridge/widgets")
            .setMethodCallHandler { call, result ->
                val json = call.arguments as? String
                try {
                    when {
                        json != null && call.method == "publish" -> Widgets.publish(applicationContext, json)
                        json != null && call.method == "snapshot" -> Widgets.snapshot(applicationContext, json)
                        json != null && call.method == "theme" -> Widgets.theme(applicationContext, json)
                        else -> return@setMethodCallHandler result.notImplemented()
                    }
                    result.success(null)
                } catch (e: Exception) {
                    // The message could quote the configuration: only the type leaves.
                    result.error("widgets", e.javaClass.simpleName, null)
                }
            }
    }
}
