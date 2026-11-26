package nz.nst.nasdaqscanner.security

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Stores the dashboard access token encrypted with an AES-256-GCM key that lives in the Android Keystore.
 * The key never leaves the Keystore (hardware-backed where the phone supports it); only the ciphertext and
 * IV are kept in private app storage, which is excluded from backups. Nothing here is ever logged.
 */
class TokenStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    @Volatile private var cached: String? = null

    fun get(): String? {
        cached?.let { return it }
        val blob = prefs.getString(KEY_TOKEN, null) ?: return null
        return try {
            val raw = Base64.decode(blob, Base64.NO_WRAP)
            val iv = raw.copyOfRange(0, IV_LEN)
            val ct = raw.copyOfRange(IV_LEN, raw.size)
            val c = Cipher.getInstance(TRANSFORM)
            c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
            String(c.doFinal(ct), Charsets.UTF_8).also { cached = it }
        } catch (e: Exception) {
            clear()          // key invalidated (e.g. device reset): ask for login again
            null
        }
    }

    fun save(token: String) {
        val c = Cipher.getInstance(TRANSFORM)
        c.init(Cipher.ENCRYPT_MODE, key())
        val ct = c.doFinal(token.toByteArray(Charsets.UTF_8))
        val blob = Base64.encodeToString(c.iv + ct, Base64.NO_WRAP)
        prefs.edit().putString(KEY_TOKEN, blob).apply()
        cached = token
    }

    fun clear() {
        cached = null
        prefs.edit().remove(KEY_TOKEN).apply()
    }

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        (ks.getEntry(ALIAS, null) as? KeyStore.SecretKeyEntry)?.let { return it.secretKey }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        gen.init(
            KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return gen.generateKey()
    }

    private companion object {
        const val ANDROID_KEYSTORE = "AndroidKeyStore"
        const val ALIAS = "nsv2_api_token_key"
        const val TRANSFORM = "AES/GCM/NoPadding"
        const val IV_LEN = 12
        const val PREFS = "nsv2_secure"
        const val KEY_TOKEN = "token_ct"
    }
}

/** Non-secret UI preferences. */
class Prefs(context: Context) {
    private val p = context.applicationContext.getSharedPreferences("nsv2_ui", Context.MODE_PRIVATE)
    var themeMode: String
        get() = p.getString("theme", "system") ?: "system"
        set(v) { p.edit().putString("theme", v).apply() }
    var autoRefreshMinutes: Int
        get() = p.getInt("refresh_min", 2)
        set(v) { p.edit().putInt("refresh_min", v).apply() }
}
