package net.cativa.apps.hifi_bridge.widget

import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLException
import javax.net.ssl.X509TrustManager

class BridgeError(val problem: Problem) : Exception(problem.name)

private const val TIMEOUT_MS = 4000
private const val MAX_BODY = 64 * 1024

fun fingerprint(der: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(der).joinToString(":") { "%02X".format(it) }

/**
 * The same rule as lib/src/trust.dart, for one connection: a pinned CA must have signed the server certificate
 * (the identity is the CA, not a host name), or the certificate itself is pinned.
 */
private class PinnedTrust(private val bridge: WidgetBridge) : X509TrustManager {
    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        val leaf = chain?.firstOrNull() ?: throw CertificateException("no certificate")
        when (bridge.pinKind) {
            "leaf" -> if (fingerprint(leaf.encoded) != bridge.pinSha256) throw CertificateException("pin")
            "ca" -> {
                val ca = CertificateFactory.getInstance("X.509").generateCertificate(
                    ByteArrayInputStream((bridge.caPem ?: "").toByteArray()),
                ) as X509Certificate
                if (fingerprint(ca.encoded) != bridge.pinSha256) throw CertificateException("pin")
                leaf.checkValidity()
                try {
                    leaf.verify(ca.publicKey)
                } catch (e: Exception) {
                    throw CertificateException("signature", e)
                }
            }
            else -> throw CertificateException("unknown pin")
        }
    }

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) =
        throw CertificateException("not a server")

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

/** Status and playback permission over `/api/v1`. No redirects, no global TLS settings. */
class BridgeClient(private val bridge: WidgetBridge, private val clock: () -> Long = System::currentTimeMillis) {
    fun status(): Snapshot = call("GET", "/api/v1/status", null)

    fun setAudio(allowed: Boolean): Snapshot =
        call("POST", "/api/v1/audio", JSONObject().put("allowed", allowed).toString())

    private fun open(path: String): HttpURLConnection {
        val c = URL("https", bridge.host, bridge.port, path).openConnection(Proxy.NO_PROXY) as HttpsURLConnection
        // "system": the platform's own validation and host name check stay in place.
        if (bridge.pinKind != "system") {
            val context = SSLContext.getInstance("TLS")
            context.init(null, arrayOf(PinnedTrust(bridge)), null)
            c.sslSocketFactory = context.socketFactory
            c.setHostnameVerifier { _, _ -> true } // identity comes from the pin
        }
        return c
    }

    /**
     * Exactly what `webui/api_v1.py` answers to a token it does not accept: no authentication challenge (a proxy has
     * to send one), JSON, and nothing but its error code. The same rule as `_isBridgeRefusal` in transport.dart.
     */
    private fun bridgeRefused(c: HttpURLConnection): Boolean {
        if (c.getHeaderField("WWW-Authenticate") != null) return false
        if (c.contentType?.substringBefore(';')?.trim()?.lowercase() != "application/json") return false
        return try {
            val bytes = ByteArray(256) // the bridge's answer is far shorter
            var size = 0
            c.errorStream?.use { input ->
                while (size < bytes.size) {
                    val n = input.read(bytes, size, bytes.size - size)
                    if (n < 0) break
                    size += n
                }
            }
            val json = JSONObject(String(bytes, 0, size, Charsets.UTF_8))
            size < bytes.size && json.length() == 1 && json.opt("error") == "unauthorized"
        } catch (e: IOException) {
            false
        } catch (e: org.json.JSONException) {
            false
        }
    }

    private fun call(method: String, path: String, body: String?): Snapshot {
        val token = bridge.token ?: throw BridgeError(Problem.SIGNED_OUT)
        var connection: HttpURLConnection? = null
        try {
            val c = open(path)
            connection = c
            c.requestMethod = method
            c.instanceFollowRedirects = false
            c.connectTimeout = TIMEOUT_MS
            c.readTimeout = TIMEOUT_MS
            c.useCaches = false
            c.setRequestProperty("Connection", "close")
            c.setRequestProperty("X-Bridge-Token", token)
            bridge.authorization?.let { c.setRequestProperty("Authorization", it) }
            if (body != null) {
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.outputStream.use { it.write(body.toByteArray()) }
            }
            val code = c.responseCode
            // Only the bridge's own refusal ends the sign-in; anything else in between is the proxy's.
            if (code == 401) throw BridgeError(if (bridgeRefused(c)) Problem.SIGNED_OUT else Problem.PROXY)
            if (code != 200) throw BridgeError(Problem.REFUSED)
            val bytes = c.inputStream.use { input ->
                val out = java.io.ByteArrayOutputStream()
                val buffer = ByteArray(4096)
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    out.write(buffer, 0, n)
                    if (out.size() > MAX_BODY) throw BridgeError(Problem.REFUSED)
                }
                out.toByteArray()
            }
            val json = JSONObject(String(bytes, Charsets.UTF_8))
            if (bridge.bridgeId != null && json.optString("bridge_id") != bridge.bridgeId) {
                throw BridgeError(Problem.CERTIFICATE)
            }
            return Snapshot.fromStatus(json, clock())
        } catch (e: BridgeError) {
            throw e
        } catch (e: SSLException) {
            throw BridgeError(Problem.CERTIFICATE)
        } catch (e: IOException) {
            throw BridgeError(Problem.OFFLINE)
        } catch (e: org.json.JSONException) {
            throw BridgeError(Problem.REFUSED)
        } finally {
            connection?.disconnect()
        }
    }
}
