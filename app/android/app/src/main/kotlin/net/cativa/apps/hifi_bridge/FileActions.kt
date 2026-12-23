package net.cativa.apps.hifi_bridge

import android.app.Activity
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.provider.OpenableColumns
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.util.UUID

/**
 * The owner app's file actions through the system's document picker (Storage Access Framework): no storage permission, only the one
 * file the owner chooses or the one place the owner names. A chosen file is copied into the app's private cache (streamed, with a size
 * cap) and handed to Dart by path; Dart uploads it and discards it. Nothing here logs a name, a path or any content.
 */
object FileNames {
    const val DIR = "picked"
    private const val MAX_NAME = 80

    /** A display name that is safe to show and to send as a header: no path parts, no control characters. */
    fun clean(raw: String?): String {
        val last = (raw ?: "").substringAfterLast('/').substringAfterLast('\\')
        val kept = last.filter { it.code in 0x20..0x7e || it.code > 0xa0 }.trim().trimStart('.')
        return kept.take(MAX_NAME).ifEmpty { "file" }
    }

    /** [file] lies inside [dir] (after resolving links and "..") and is not [dir] itself. */
    fun isInside(dir: File, file: File): Boolean {
        val base = dir.canonicalFile
        val target = try { file.canonicalFile } catch (e: IOException) { return false }
        return target != base && target.path.startsWith(base.path + File.separator)
    }

    /** What the picker's copy ends with: null (no stream for the chosen entry) is "unreadable", only a source over the cap is "too_large". */
    fun pickError(input: InputStream?, out: File, max: Long): String? {
        if (input == null) return "unreadable"
        val size = input.use { copyCapped(it, out, max) }
        return if (size == -1L) "too_large" else null
    }

    fun sweep(cache: File) {
        File(cache, DIR).listFiles()?.forEach { it.delete() }
    }

    /** Copies at most [max] bytes; returns the count, or -1 when the source is longer (the partial copy is the caller's to delete). */
    fun copyCapped(input: InputStream, out: File, max: Long): Long {
        var total = 0L
        out.outputStream().use { sink ->
            val buf = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                total += n
                if (total > max) return -1
                sink.write(buf, 0, n)
            }
        }
        return total
    }
}

class FileActions(private val activity: Activity) {
    private val main = Handler(Looper.getMainLooper())
    private var pending: MethodChannel.Result? = null
    private var pendingText: String? = null
    private var pendingMax = 0L

    private fun busy(result: MethodChannel.Result): Boolean {
        if (pending != null) {
            result.error("busy", null, null)
            return true
        }
        pending = result
        return false
    }

    fun pick(mimeTypes: List<String>, maxBytes: Long, result: MethodChannel.Result) {
        if (busy(result)) return
        pendingMax = maxBytes
        val types = mimeTypes.ifEmpty { listOf("*/*") }
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray()).putExtra(Intent.EXTRA_LOCAL_ONLY, true)
        start(intent, PICK)
    }

    fun save(name: String, mime: String, text: String, result: MethodChannel.Result) {
        if (busy(result)) return
        pendingText = text
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime.ifEmpty { "application/octet-stream" })
            .putExtra(Intent.EXTRA_TITLE, FileNames.clean(name))
        start(intent, SAVE)
    }

    private fun start(intent: Intent, code: Int) {
        try {
            activity.startActivityForResult(intent, code)
        } catch (e: Exception) {
            finish { it.error("no_picker", e.javaClass.simpleName, null) }
        }
    }

    fun discard(path: String): Boolean {
        val file = File(path)
        val dir = File(activity.cacheDir, FileNames.DIR)
        return FileNames.isInside(dir, file) && file.delete()
    }

    private fun finish(answer: (MethodChannel.Result) -> Unit) {
        val r = pending ?: return
        pending = null
        pendingText = null
        answer(r)
    }

    /** True when the result was ours. */
    fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?): Boolean {
        if (requestCode != PICK && requestCode != SAVE) return false
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            pendingText = null
            finish { it.success(null) }                      // the owner cancelled: no error
            return true
        }
        val resolver = activity.contentResolver
        if (requestCode == PICK) {
            val max = pendingMax
            Thread {
                try {
                    val dir = File(activity.cacheDir, FileNames.DIR).apply { mkdirs() }
                    val out = File(dir, UUID.randomUUID().toString() + ".bin")
                    val failure = FileNames.pickError(resolver.openInputStream(uri), out, max)
                    if (failure != null) {
                        out.delete()
                        main.post { finish { it.error(failure, null, null) } }
                    } else {
                        val size = out.length()
                        val name = FileNames.clean(displayName(resolver, uri))
                        main.post { finish { it.success(mapOf("path" to out.path, "name" to name, "size" to size)) } }
                    }
                } catch (e: Exception) {
                    main.post { finish { it.error("unreadable", e.javaClass.simpleName, null) } }
                }
            }.start()
        } else {
            val text = pendingText ?: ""
            Thread {
                try {
                    val ok = resolver.openOutputStream(uri, "wt")?.use { it.write(text.toByteArray(Charsets.UTF_8)); true } ?: false
                    main.post { finish { it.success(ok) } }
                } catch (e: Exception) {
                    main.post { finish { it.error("unwritable", e.javaClass.simpleName, null) } }
                }
            }.start()
        }
        return true
    }

    private fun displayName(resolver: ContentResolver, uri: Uri): String? =
        try {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
                if (it.moveToFirst()) it.getString(0) else null
            }
        } catch (e: Exception) {
            null
        }

    companion object {
        const val PICK = 4711
        const val SAVE = 4712
        fun sweep(context: Context) = FileNames.sweep(context.cacheDir)
    }
}
