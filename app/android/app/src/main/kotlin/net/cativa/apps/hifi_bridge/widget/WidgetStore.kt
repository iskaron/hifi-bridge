package net.cativa.apps.hifi_bridge.widget

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Encrypts what contains tokens. Replaced in tests: Robolectric has no Keystore. */
interface Vault {
    fun seal(plain: String): String
    fun open(sealed: String): String
}

/** AES-GCM with a key that never leaves the Android Keystore. */
class KeystoreVault : Vault {
    private val alias = "hifi-bridge-widgets"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as SecretKey?)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    override fun seal(plain: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        val data = cipher.iv + cipher.doFinal(plain.toByteArray())
        return Base64.encodeToString(data, Base64.NO_WRAP)
    }

    override fun open(sealed: String): String {
        val data = Base64.decode(sealed, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, 12))
        return String(cipher.doFinal(data, 12, data.size - 12))
    }
}

class WidgetStore(context: Context, private val vault: Vault) {
    private val prefs = context.getSharedPreferences("widgets", Context.MODE_PRIVATE)

    fun bridges(): List<WidgetBridge> = try {
        prefs.getString("config", null)?.let { WidgetBridge.parse(vault.open(it)) } ?: emptyList()
    } catch (e: Exception) {
        emptyList() // key lost (restore to another phone): the app publishes again
    }

    fun publish(json: String) {
        val ids = WidgetBridge.parse(json).map { it.id }.toSet()
        val edit = prefs.edit().putString("config", vault.seal(json))
        for (key in prefs.all.keys) {
            if (key.startsWith("snapshot:") && key.removePrefix("snapshot:") !in ids) edit.remove(key)
        }
        // A new sign-in clears an old "signed out".
        for (id in ids) {
            if (snapshot(id).problem == Problem.SIGNED_OUT) edit.remove("snapshot:$id")
        }
        edit.apply()
    }

    fun snapshot(id: String): Snapshot = try {
        prefs.getString("snapshot:$id", null)?.let { Snapshot.parse(it) } ?: Snapshot()
    } catch (e: Exception) {
        Snapshot()
    }

    fun save(id: String, snapshot: Snapshot) = prefs.edit().putString("snapshot:$id", snapshot.toJson()).apply()

    fun bridgeOf(widget: Int): String? = prefs.getString("widget:$widget", null)
    fun assign(widget: Int, bridge: String) = prefs.edit().putString("widget:$widget", bridge).apply()
    fun forget(widget: Int) = prefs.edit().remove("widget:$widget").apply()
}
