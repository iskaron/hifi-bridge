package net.cativa.apps.hifi_bridge

import android.app.Application
import android.appwidget.AppWidgetManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.drawable.AdaptiveIconDrawable
import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.TextView
import androidx.test.core.app.ApplicationProvider
import net.cativa.apps.hifi_bridge.widget.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.net.InetAddress
import java.security.KeyFactory
import java.security.KeyStore
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import java.security.spec.PKCS8EncodedKeySpec
import java.util.Base64
import java.util.concurrent.AbstractExecutorService
import java.util.concurrent.TimeUnit
import javax.net.ssl.KeyManagerFactory
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLServerSocket
import javax.net.ssl.SSLSocket
import kotlin.concurrent.thread

/** Throw-away certificates shaped like the bridge's (name-constrained CA). */
private class Pki(name: String) {
    private val dir = File.createTempFile("pki", name).let { it.delete(); it.mkdirs(); it }

    private fun openssl(vararg args: String) {
        val p = ProcessBuilder(listOf("openssl") + args).directory(dir).redirectErrorStream(true).start()
        val out = p.inputStream.bufferedReader().readText()
        check(p.waitFor(30, TimeUnit.SECONDS) && p.exitValue() == 0) { out }
    }

    init {
        openssl(
            "req", "-x509", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", "ca.key", "-out", "ca.crt", "-days", "30", "-subj", "/CN=test CA $name",
            "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
            "-addext", "nameConstraints=critical,permitted;DNS:local,permitted;IP:127.0.0.0/255.0.0.0",
        )
        File(dir, "ext").writeText("subjectAltName=IP:127.0.0.2\nextendedKeyUsage=serverAuth\n")
        openssl(
            "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-keyout", "s.key", "-out", "s.csr", "-subj", "/CN=hifi-bridge",
        )
        openssl(
            "x509", "-req", "-in", "s.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-days", "20",
            "-extfile", "ext", "-set_serial", "2", "-out", "s.crt",
        )
        openssl("pkcs8", "-topk8", "-nocrypt", "-in", "s.key", "-out", "s.p8")
    }

    private fun cert(file: String) = CertificateFactory.getInstance("X.509")
        .generateCertificate(File(dir, file).inputStream()) as X509Certificate

    val caPem: String = File(dir, "ca.crt").readText()
    val caSha = fingerprint(cert("ca.crt").encoded)
    val leafSha = fingerprint(cert("s.crt").encoded)

    fun context(): SSLContext {
        val der = Base64.getMimeDecoder()
            .decode(File(dir, "s.p8").readText().replace(Regex("-----[^-]+-----"), ""))
        val key = KeyFactory.getInstance("EC").generatePrivate(PKCS8EncodedKeySpec(der))
        val store = KeyStore.getInstance("PKCS12").apply {
            load(null)
            setKeyEntry("s", key, charArrayOf(), arrayOf(cert("s.crt"), cert("ca.crt")))
        }
        val keys = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm())
            .apply { init(store, charArrayOf()) }
        return SSLContext.getInstance("TLS").apply { init(keys.keyManagers, null, null) }
    }
}

/** STUB bridge over real TLS. */
private class StubBridge(pki: Pki) {
    var allowed = true
    var code = 200
    var id = "b1"
    var type = "application/json"
    var challenge: String? = null

    /** Instead of the status; null answers a 401 as the bridge does. */
    var reply: String? = null
    val requests = mutableListOf<String>()
    private val server = pki.context().serverSocketFactory
        .createServerSocket(0, 16, InetAddress.getByName("127.0.0.1")) as SSLServerSocket
    val port get() = server.localPort

    init {
        thread(isDaemon = true) {
            while (!server.isClosed) {
                try {
                    (server.accept() as SSLSocket).use { serve(it) }
                } catch (e: java.io.IOException) {
                    // a refused handshake or the end of the test
                }
            }
        }
    }

    private fun serve(socket: SSLSocket) {
        socket.soTimeout = 5000
        val input = socket.inputStream.buffered()
        fun line(): String {
            val out = StringBuilder()
            while (true) {
                val c = input.read()
                if (c < 0 || c == '\n'.code) return out.toString().trimEnd('\r')
                out.append(c.toChar())
            }
        }
        val start = line().split(" ")
        if (start.size < 2) return
        val headers = generateSequence { line().ifEmpty { null } }
            .associate { it.substringBefore(":").lowercase() to it.substringAfter(":").trim() }
        val body = ByteArray(headers["content-length"]?.toInt() ?: 0)
        var read = 0
        while (read < body.size) {
            val n = input.read(body, read, body.size - read)
            if (n < 0) return
            read += n
        }
        val text = body.decodeToString()
        synchronized(requests) {
            requests += "${start[0]} ${start[1]} ${headers["x-bridge-token"]} ${headers["authorization"]} $text"
        }
        if (code == 200 && start[1] == "/api/v1/audio") allowed = JSONObject(text).getBoolean("allowed")
        val answer = JSONObject().put("headline", "playing").put("audio_allowed", allowed)
            .put("bridge_id", id).put("now_playing", "Miles Davis – So What")
            .put("connected_device", JSONObject().put("name", "Pixel 8")).toString()
        val sent = (reply ?: if (code == 401) "{\"error\": \"unauthorized\"}" else answer).toByteArray()
        val location = if (code == 302) "Location: https://127.0.0.1:1/x\r\n" else ""
        val asks = challenge?.let { "WWW-Authenticate: $it\r\n" } ?: ""
        socket.outputStream.write(
            "HTTP/1.1 $code X\r\n$location${asks}Content-Type: $type\r\nContent-Length: ${sent.size}\r\nConnection: close\r\n\r\n"
                .toByteArray() + sent,
        )
        socket.outputStream.flush()
    }

    fun stop() = server.close()
}

private object PlainVault : Vault {
    override fun seal(plain: String) = plain.reversed()
    override fun open(sealed: String) = sealed.reversed()
}

private class Direct : AbstractExecutorService() {
    override fun execute(command: Runnable) = command.run()
    override fun shutdown() {}
    override fun shutdownNow() = mutableListOf<Runnable>()
    override fun isShutdown() = false
    override fun isTerminated() = false
    override fun awaitTermination(timeout: Long, unit: TimeUnit) = true
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class WidgetTest {
    private val context: Application get() = ApplicationProvider.getApplicationContext()
    private val pki = Pki("own")
    private lateinit var server: StubBridge
    private var now = 1_797_508_980_000L

    @Before
    fun start() {
        server = StubBridge(pki)
        Widgets.vault = { PlainVault }
        Widgets.executor = Direct()
        Widgets.clock = { now }
    }

    @After
    fun stop() = server.stop()

    private fun bridge(
        kind: String = "ca", sha: String = pki.caSha, pem: String? = pki.caPem, token: String? = "widget-token",
        authorization: String? = null,
    ) = WidgetBridge("1", "Kitchen", "127.0.0.1", server.port, kind, sha, pem, "b1", token, authorization)

    private fun config(b: WidgetBridge) = JSONArray().put(
        JSONObject().put("id", b.id).put("name", b.name).put("host", b.host).put("port", b.port)
            .put("pinKind", b.pinKind).put("pinSha256", b.pinSha256).put("caPem", b.caPem)
            .put("bridgeId", b.bridgeId).put("token", b.token).put("authorization", b.authorization),
    ).toString()

    private fun problem(run: () -> Unit) = assertThrows(BridgeError::class.java) { run() }.problem

    @Test
    fun caPinAcceptsItsServerAndSendsTokenAndProxyLogin() {
        // The certificate is for another address: the identity is the CA.
        val status = BridgeClient(bridge(authorization = "Basic cHJveHk=")).status()
        assertEquals(true, status.audioAllowed)
        assertEquals("Pixel 8", status.connectedDevice)
        assertEquals("GET /api/v1/status widget-token Basic cHJveHk= ", server.requests.single())
        assertNotNull(BridgeClient(bridge("leaf", pki.leafSha, null)).status())
    }

    @Test
    fun aForeignCertificateReceivesNothing() {
        val other = Pki("other")
        assertEquals(Problem.CERTIFICATE, problem { BridgeClient(bridge(sha = other.caSha, pem = other.caPem)).status() })
        assertEquals(Problem.CERTIFICATE, problem { BridgeClient(bridge("leaf", other.leafSha, null)).status() })
        // A pin whose stored PEM does not match the accepted fingerprint.
        assertEquals(Problem.CERTIFICATE, problem { BridgeClient(bridge(pem = other.caPem)).status() })
        // Platform trust never falls back to the pin rules.
        assertEquals(Problem.CERTIFICATE, problem { BridgeClient(bridge("system", "", null)).status() })
        assertTrue(server.requests.isEmpty())
    }

    @Test
    fun refusalsIdentityRedirectsAndOutage() {
        server.code = 401
        assertEquals(Problem.SIGNED_OUT, problem { BridgeClient(bridge()).status() })
        server.code = 403
        assertEquals(Problem.REFUSED, problem { BridgeClient(bridge()).setAudio(false) })
        server.code = 302
        assertEquals(Problem.REFUSED, problem { BridgeClient(bridge()).status() })
        assertEquals(3, server.requests.size)
        server.code = 200
        server.id = "another"
        assertEquals(Problem.CERTIFICATE, problem { BridgeClient(bridge()).status() })
        assertEquals(Problem.SIGNED_OUT, problem { BridgeClient(bridge(token = null)).status() })
        server.stop()
        assertEquals(Problem.OFFLINE, problem { BridgeClient(bridge()).status() })
    }

    @Test
    fun onlyTheBridgesOwnRefusalSignsOut() {
        server.code = 401
        assertEquals(Problem.SIGNED_OUT, problem { BridgeClient(bridge()).status() })
        assertEquals(Problem.SIGNED_OUT, problem { BridgeClient(bridge()).setAudio(false) })
        val words = "{\"error\": \"unauthorized\"}"
        val others = listOf(
            Triple("Basic realm=x", "text/html", "no"),
            Triple("Bearer realm=x", "application/json", words),
            Triple("Digest realm=x", "text/html", "no"),
            Triple(null, "text/html", "<h1>401</h1>"),
            Triple(null, "application/json", "{\"message\": \"Unauthorized\"}"),
            Triple(null, "application/json", "{\"error\": \"unauthorized\", \"by\": \"gw\"}"),
            Triple(null, "text/plain", words),
            Triple(null, "application/json", ""),
        )
        for ((challenge, type, body) in others) {
            server.challenge = challenge
            server.type = type
            server.reply = body
            assertEquals("$challenge $type $body", Problem.PROXY, problem { BridgeClient(bridge()).status() })
        }
    }

    @Test
    fun onlyAFreshKnownStateCanBeSwitched() {
        val fresh = Snapshot(now, "ready", true)
        fun face(s: Snapshot, pending: Boolean = false) = Face(bridge(), s, pending, now)
        assertEquals(false, face(fresh).wanted)
        assertEquals(true, face(fresh.copy(audioAllowed = false)).wanted)
        assertNull(face(fresh.copy(audioAllowed = null)).wanted)
        assertNull(face(fresh.copy(problem = Problem.OFFLINE)).wanted)
        assertNull(face(fresh.copy(at = now - STALE_AFTER_MS - 1)).wanted)
        assertNull(face(fresh, pending = true).wanted)
        assertEquals(Toggle.UNKNOWN, face(fresh.copy(problem = Problem.SIGNED_OUT)).toggle)
        assertNull(Face(null, fresh, false, now).wanted)
    }

    private fun place(kind: Kind): Int {
        val manager = shadowOf(AppWidgetManager.getInstance(context))
        val id = manager.createWidget(kind.provider, kind.layout)
        Widgets.store(context).assign(id, "1")
        return id
    }

    private fun view(widget: Int) = shadowOf(AppWidgetManager.getInstance(context)).getViewFor(widget)
    private fun text(widget: Int, id: Int) = view(widget).findViewById<TextView>(id).text.toString()

    private fun broadcast(kind: Kind, widget: Int, action: String, allowed: Boolean? = null) {
        val intent = Intent(action).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widget)
        if (allowed != null) intent.putExtra(Widgets.ALLOWED, allowed)
        kind.provider.getDeclaredConstructor().newInstance().onReceive(context, intent)
    }

    @Test
    fun toggleShowsWhatTheBridgeAnsweredAndOfflineKeepsTheOldState() {
        val widget = place(Kind.STATUS)
        Widgets.publish(context, config(bridge()))
        assertTrue(text(widget, R.id.status).startsWith("Playing"))
        broadcast(Kind.STATUS, widget, Widgets.TOGGLE, false)
        assertFalse(server.allowed)
        assertEquals(false, Widgets.store(context).snapshot("1").audioAllowed)

        server.code = 403 // refused: no success is shown
        broadcast(Kind.STATUS, widget, Widgets.TOGGLE, true)
        assertEquals(false, Widgets.store(context).snapshot("1").audioAllowed)
        assertTrue(text(widget, R.id.status).startsWith("Refused"))

        server.stop()
        now += 60_000
        broadcast(Kind.STATUS, widget, Widgets.REFRESH)
        val kept = Widgets.store(context).snapshot("1")
        assertEquals(Problem.OFFLINE, kept.problem)
        assertEquals(false, kept.audioAllowed)
        assertTrue(text(widget, R.id.status).startsWith("Offline · "))
        // The kept value is not presented as current.
        val large = place(Kind.NOW)
        Widgets.redraw(context)
        assertEquals("Unknown", text(large, R.id.phone))
    }

    @Test
    fun aSignedOutAnswerOnlyStopsTheWidgetNeverDeletesTheToken() {
        // The bridge's 401 shape can be copied by a proxy: the widget stops switching and asks to sign in in the app,
        // but keeps the token it was given and sends nothing else.
        val widget = place(Kind.STATUS)
        Widgets.publish(context, config(bridge()))
        server.code = 401
        now += 60_000
        broadcast(Kind.STATUS, widget, Widgets.REFRESH)
        assertEquals(Problem.SIGNED_OUT, Widgets.store(context).snapshot("1").problem)
        assertEquals("widget-token", Widgets.store(context).bridges().single().token)
        broadcast(Kind.STATUS, widget, Widgets.TOGGLE, false)
        assertTrue(server.allowed) // nothing was switched while signed out
        assertFalse(server.requests.any { it.contains("POST") || it.contains("revoke") })
        assertEquals("widget-token", Widgets.store(context).bridges().single().token)
    }

    @Test
    fun aButtonDrawnWhileFreshDoesNotSwitchOnceTheStateIsOld() {
        val widget = place(Kind.STATUS)
        Widgets.publish(context, config(bridge()))
        now += STALE_AFTER_MS + 1 // nothing redrew the widget: it still offers "block"
        val before = server.requests.size
        broadcast(Kind.STATUS, widget, Widgets.TOGGLE, false)
        assertTrue(server.allowed)
        assertEquals(before + 1, server.requests.size)
        assertTrue(server.requests.last().toString(), server.requests.last().contains("GET /api/v1/status"))
        // Fresh again: the next tap switches.
        broadcast(Kind.STATUS, widget, Widgets.TOGGLE, false)
        assertFalse(server.allowed)
    }

    /** Runs [meanwhile] once, after a request was answered and before its result is stored. */
    private fun duringTheNextRequest(meanwhile: () -> Unit) {
        var armed = true
        Widgets.clock = {
            if (armed) {
                armed = false
                meanwhile()
            }
            now
        }
    }

    private fun appSays(headline: String, allowed: Boolean) = Widgets.snapshot(
        context, JSONObject(Snapshot(now, headline, allowed).toJson()).put("id", "1").toString(),
    )

    @Test
    fun aLateAnswerDoesNotOverwriteANewerOne() {
        Widgets.publish(context, config(bridge()))
        duringTheNextRequest { appSays("audio_disabled", false) }
        Widgets.refresh(context, "1")
        assertEquals("audio_disabled", Widgets.store(context).snapshot("1").headline)
        // A switch that was overtaken looks once more instead of keeping what was said before it took effect.
        duringTheNextRequest { appSays("playing", true) }
        Widgets.refresh(context, "1", false)
        assertFalse(server.allowed)
        assertEquals(false, Widgets.store(context).snapshot("1").audioAllowed)
    }

    @Test
    fun anAnswerForAWithdrawnSignInIsDropped() {
        val widget = place(Kind.STATUS)
        Widgets.publish(context, config(bridge()))
        duringTheNextRequest { Widgets.publish(context, config(bridge(token = null))) }
        val at = Widgets.store(context).snapshot("1").at
        now += 1000
        Widgets.refresh(context, "1")
        assertEquals(at, Widgets.store(context).snapshot("1").at)
        assertEquals("Sign in in the app", text(widget, R.id.status))
    }

    @Test
    fun removedBridgeSignedOutAndStoredSecrets() {
        val widget = place(Kind.NOW)
        Widgets.publish(context, config(bridge()))
        assertEquals("Miles Davis – So What", text(widget, R.id.title))
        val stored = context.getSharedPreferences("widgets", 0).all.values.joinToString()
        assertFalse(stored.contains("widget-token"))
        Widgets.publish(context, config(bridge(token = null)))
        assertEquals("Sign in in the app", text(widget, R.id.status))
        assertEquals("—", text(widget, R.id.title))
        Widgets.publish(context, "[]")
        assertEquals("Tap to choose", text(widget, R.id.status))
        assertNull(Widgets.store(context).snapshot("1").headline)
    }

    private fun picture(kind: Kind, face: Face, widthDp: Int, heightDp: Int, file: String) {
        val density = context.resources.displayMetrics.density
        val w = (widthDp * density).toInt()
        val h = (heightDp * density).toInt()
        val parent = FrameLayout(context)
        val view = Widgets.render(context, kind, 7, face).apply(context, parent)
        parent.addView(view, FrameLayout.LayoutParams(w, h))
        parent.measure(
            View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY),
        )
        parent.layout(0, 0, w, h)
        // Touch targets: at least 48 dp.
        for (id in listOf(R.id.toggle, R.id.refresh)) {
            val button = view.findViewById<ImageButton>(id) ?: continue
            assertTrue("$file target", button.width >= 48 * density - 1 && button.height >= 48 * density - 1)
            assertTrue("$file inside", button.right <= w && button.height <= h)
            assertFalse(button.contentDescription.isNullOrEmpty())
        }
        // Nothing is clipped, and status with its time is never cut off.
        fun inside(v: View) {
            if (v.visibility == View.VISIBLE && v is TextView) {
                var bottom = v.bottom
                var up = v.parent as View
                while (up !== view) {
                    bottom += up.top
                    up = up.parent as View
                }
                assertTrue("$file clipped: ${v.text}", bottom <= h && v.height >= v.lineHeight)
            }
            if (v is android.view.ViewGroup) (0 until v.childCount).forEach { inside(v.getChildAt(it)) }
        }
        inside(view)
        view.findViewById<TextView>(R.id.status)?.let {
            assertEquals("$file: ${it.text}", 0, it.layout.getEllipsisCount(0))
        }
        val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        parent.draw(Canvas(bitmap))
        val colours = HashSet<Int>()
        for (x in 0 until w step 3) for (y in 0 until h step 3) colours.add(bitmap.getPixel(x, y))
        assertTrue("$file is blank", colours.size > 3)
        val out = File("../../screenshots/widgets").apply { mkdirs() }
        File(out, "$file.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Test
    fun renderedInBothLanguagesAndColourModes() {
        val playing = Snapshot(now, "playing", true, "Miles Davis – So What", "Pixel 8")
        val states = mapOf(
            "playing" to playing,
            "blocked" to playing.copy(headline = "audio_disabled", audioAllowed = false, nowPlaying = null),
            "offline" to playing.copy(problem = Problem.OFFLINE),
        )
        for ((language, mode) in listOf("en" to "notnight", "de" to "night")) {
            RuntimeEnvironment.setQualifiers("+$language-$mode-xhdpi")
            for ((state, snapshot) in states) {
                val face = Face(bridge(), snapshot, false, now)
                val suffix = "$state-$language-${if (mode == "night") "dark" else "light"}"
                picture(Kind.PLAYBACK, face, 72, 84, "1x1-$suffix")
                // The smallest size the launcher may give.
                picture(Kind.STATUS, face, 250, 56, "4x1-$suffix")
                picture(Kind.NOW, face, 250, 110, "4x2-$suffix")
            }
        }
    }

    @Test
    @Suppress("DEPRECATION")
    fun debugVariantIsItsOwnApp() {
        val app: Application = ApplicationProvider.getApplicationContext()
        val id = "net.cativa.apps.hifi_bridge.debug"
        assertEquals(id, app.packageName)
        val info = app.packageManager.getPackageInfo(
            id, PackageManager.GET_RECEIVERS or PackageManager.GET_PROVIDERS or PackageManager.GET_ACTIVITIES,
        )
        assertEquals("Hi-Fi Bridge Dev", app.packageManager.getApplicationLabel(info.applicationInfo!!))
        // Authorities are unique per installed app, so none may carry the production ID.
        for (provider in info.providers.orEmpty()) assertTrue(provider.authority, provider.authority.startsWith("$id."))
        val receivers = info.receivers.orEmpty().map { it.name }
        for (widget in listOf("PlaybackWidget", "StatusWidget", "NowPlayingWidget")) {
            assertTrue(widget, "net.cativa.apps.hifi_bridge.widget.$widget" in receivers)
        }
        assertTrue(info.activities.orEmpty().any { it.name == "net.cativa.apps.hifi_bridge.widget.WidgetConfigActivity" })
        // Widget headlines are looked up by name under the installed package.
        assertNotEquals(0, app.resources.getIdentifier("h_ready", "string", app.packageName))
    }

    @Test
    fun launcherIconIsTheAdaptiveMark() {
        val app: Application = ApplicationProvider.getApplicationContext()
        val icon = app.getDrawable(app.applicationInfo.icon)!!
        assertTrue(icon.javaClass.name, icon is AdaptiveIconDrawable)
        val bitmap = Bitmap.createBitmap(216, 216, Bitmap.Config.ARGB_8888)
        icon.setBounds(0, 0, 216, 216)
        icon.draw(Canvas(bitmap))
        // A row through the bars: five separate runs that are not the tile, cyan on the left, violet on the right.
        val tile = 0xFF111827.toInt()
        val row = 96
        val lit = (0 until 216).filter { bitmap.getPixel(it, row) != tile && android.graphics.Color.alpha(bitmap.getPixel(it, row)) == 255 }
        assertEquals(5, lit.count { it - 1 !in lit })
        assertTrue(android.graphics.Color.green(bitmap.getPixel(lit.first() + 2, row)) > android.graphics.Color.green(bitmap.getPixel(lit.last() - 2, row)))
        val out = File("../../screenshots/launcher").apply { mkdirs() }
        File(out, "launcher-debug.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun palette(mode: String, surface: String = "#ff0000") = JSONObject().put("mode", mode).apply {
        for ((name, ink) in listOf("light" to "#112233", "dark" to "#445566")) {
            put(name, JSONObject().put("surface", surface).put("ink", ink).put("muted", ink).put("accent", "#00ff00")
                .put("accent-ink", "#000000").put("line", "#0000ff"))
        }
    }.toString()

    @Test
    fun widgetsFollowTheSelectedThemeAndIgnoreBadColours() {
        RuntimeEnvironment.setQualifiers("+en-notnight")
        val widget = place(Kind.STATUS)
        Widgets.publish(context, config(bridge()))
        fun name() = view(widget).findViewById<TextView>(R.id.name).currentTextColor
        val builtIn = name()
        Widgets.theme(context, palette("system"))
        assertEquals(0xFF112233.toInt(), name())
        Widgets.theme(context, palette("dark"))
        assertEquals(0xFF445566.toInt(), name())
        // Not a colour, or not a palette at all: the last good one stays.
        for (bad in listOf(palette("dark", "red"), palette("dark", "#12"), "{}", "x")) Widgets.theme(context, bad)
        assertEquals(0xFF445566.toInt(), name())
        assertNotEquals(builtIn, name())
    }
}
