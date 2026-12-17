package net.cativa.apps.hifi_bridge

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import net.cativa.apps.hifi_bridge.widget.Widgets

class MainActivity : FlutterActivity() {
    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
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
