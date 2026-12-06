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

/** Non-secret UI preferences (private app storage; kept across updates because the app id/signing key never change). */
class Prefs(context: Context) {
    private val p = context.applicationContext.getSharedPreferences("nsv2_ui", Context.MODE_PRIVATE)
    var themeMode: String
        get() = p.getString("theme_v2", "dark") ?: "dark"            // dark by default (Phase 5)
        set(v) { p.edit().putString("theme_v2", v).apply() }
    var updatePromptDismissed: String?                               // version whose "update now?" prompt was closed
        get() = p.getString("update_dismissed", null)
        set(v) { p.edit().putString("update_dismissed", v).apply() }
    var language: String                                             // owner 2026-12-02: Vietnamese by default
        get() = p.getString("lang", "vi") ?: "vi"
        set(v) { p.edit().putString("lang", v).apply() }
    var autoRefresh: Boolean
        get() = p.getBoolean("auto_refresh", true)
        set(v) { p.edit().putBoolean("auto_refresh", v).apply() }
    var refreshSeconds: Int
        get() = p.getInt("refresh_s", 30)
        set(v) { p.edit().putInt("refresh_s", v).apply() }
    var flashEnabled: Boolean
        get() = p.getBoolean("flash", true)
        set(v) { p.edit().putBoolean("flash", v).apply() }
    var flashMs: Int
        get() = p.getInt("flash_ms", 600)
        set(v) { p.edit().putInt("flash_ms", v).apply() }
    var reduceMotion: Boolean
        get() = p.getBoolean("reduce_motion", false)
        set(v) { p.edit().putBoolean("reduce_motion", v).apply() }
    var presetsJson: String
        get() = p.getString("filter_presets", "[]") ?: "[]"
        set(v) { p.edit().putString("filter_presets", v).apply() }
    /** Alert notification settings as JSON (see core AlertSettings). */
    var alertSettingsJson: String?
        get() = p.getString("alert_settings", null)
        set(v) { p.edit().putString("alert_settings", v).apply() }
    var readState: String?
        get() = p.getString("alert_read", null)
        set(v) { p.edit().putString("alert_read", v).apply() }
    /** Highest alert id already considered for notifications; -1 = not initialised (never flood old alerts). */
    var lastNotifiedId: Long
        get() = p.getLong("alert_last_notified_id", -1L)
        set(v) { p.edit().putLong("alert_last_notified_id", v).apply() }
    /** symbol -> epoch seconds of the last notification (client cooldown), "SYM=123,SYM2=456". */
    var lastNotifiedAt: Map<String, Long>
        get() = (p.getString("alert_last_at", "") ?: "").split(',').mapNotNull {
            val kv = it.split('='); if (kv.size == 2) kv[1].toLongOrNull()?.let { t -> kv[0] to t } else null }.toMap()
        set(v) { p.edit().putString("alert_last_at", v.entries.sortedByDescending { it.value }.take(200)
            .joinToString(",") { "${it.key}=${it.value}" }).apply() }
    var lastMonitorRun: Long
        get() = p.getLong("monitor_last_run", 0L)
        set(v) { p.edit().putLong("monitor_last_run", v).apply() }
    var lastMonitorResult: String
        get() = p.getString("monitor_last_result", "never") ?: "never"
        set(v) { p.edit().putString("monitor_last_result", v).apply() }
    var detailAdvanced: Boolean
        get() = p.getBoolean("detail_advanced", false)
        set(v) { p.edit().putBoolean("detail_advanced", v).apply() }
    // Trade Ideas preferences (0.7.0)
    var ideasDecision: String
        get() = p.getString("ideas_decision", "BUY") ?: "BUY"
        set(v) { p.edit().putString("ideas_decision", v).apply() }
    var ideasHorizon: String
        get() = p.getString("ideas_horizon", "5") ?: "5"
        set(v) { p.edit().putString("ideas_horizon", v).apply() }
    var ideasSort: String?
        get() = p.getString("ideas_sort", null)
        set(v) { p.edit().putString("ideas_sort", v).apply() }
    var ideasTopN: Int
        get() = p.getInt("ideas_top_n_v2", 5)                        // 0.8.0: top 5 per group by default
        set(v) { p.edit().putInt("ideas_top_n_v2", v).apply() }
    var ideasShowShadow: Boolean
        get() = p.getBoolean("ideas_shadow_v2", true)                 // owner: always show, clearly labelled
        set(v) { p.edit().putBoolean("ideas_shadow_v2", v).apply() }
    var marquee: Boolean
        get() = p.getBoolean("marquee", true)
        set(v) { p.edit().putBoolean("marquee", v).apply() }
    var watchlistCache: Set<String>
        get() = p.getStringSet("watch_cache", emptySet()) ?: emptySet()
        set(v) { p.edit().putStringSet("watch_cache", v).apply() }
}
