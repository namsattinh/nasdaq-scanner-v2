package nz.nst.nasdaqscanner.monitor

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.runBlocking
import nz.nst.nasdaqscanner.BuildConfig
import nz.nst.nasdaqscanner.MainActivity
import nz.nst.nasdaqscanner.R
import nz.nst.nasdaqscanner.core.Alert
import nz.nst.nasdaqscanner.core.AlertRules
import nz.nst.nasdaqscanner.core.AlertSettings
import nz.nst.nasdaqscanner.core.ApiResult
import nz.nst.nasdaqscanner.core.Fmt
import nz.nst.nasdaqscanner.core.ScannerApi
import nz.nst.nasdaqscanner.core.ScannerJson
import nz.nst.nasdaqscanner.core.Severity
import nz.nst.nasdaqscanner.security.Prefs
import nz.nst.nasdaqscanner.security.TokenStore
import java.time.Instant
import java.time.ZoneId
import kotlin.concurrent.thread

/**
 * Background alert monitoring without any paid or third-party push service:
 * Android JobScheduler runs [AlertCheckJob] about every 15 minutes (the Android minimum; the system may
 * delay it further in Doze / battery saver), only with network. Each run makes ONE conditional request
 * (ETag) to the verified backend; new server alerts that pass the user's rules become local notifications.
 * This is NOT realtime push: data is delayed SIP and checks are periodic. Documented in the app and RUNBOOK.
 */
object AlertMonitor {
    const val JOB_ID = 7301
    const val EXTRA_SYMBOL = "nz.nst.nasdaqscanner.SYMBOL"
    const val CH_CRITICAL = "alerts_critical"
    const val CH_STANDARD = "alerts_standard"
    const val CH_VIBRATE = "alerts_vibrate"
    const val CH_SILENT = "alerts_silent"
    private const val PERIOD_MS = 15 * 60 * 1000L

    fun loadSettings(prefs: Prefs): AlertSettings = try {
        prefs.alertSettingsJson?.let { ScannerJson.decodeFromString(AlertSettings.serializer(), it) } ?: AlertSettings()
    } catch (e: Exception) { AlertSettings() }

    fun saveSettings(prefs: Prefs, s: AlertSettings) {
        prefs.alertSettingsJson = ScannerJson.encodeToString(AlertSettings.serializer(), s)
    }

    fun canNotify(ctx: Context): Boolean =
        (Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED) && NotificationManagerCompat.from(ctx).areNotificationsEnabled()

    fun ensureChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        val sound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
        val attrs = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).build()
        fun ch(id: String, name: String, imp: Int, withSound: Boolean, vibrate: Boolean, desc: String) =
            NotificationChannel(id, name, imp).apply {
                description = desc
                if (withSound) setSound(sound, attrs) else setSound(null, null)
                enableVibration(vibrate)
            }
        nm.createNotificationChannels(listOf(
            ch(CH_CRITICAL, "Critical alerts", NotificationManager.IMPORTANCE_HIGH, true, true,
                "Very unusual intraday volume (slot RVOL ≥ 8 or spike ≥ 6). Delayed data, not realtime."),
            ch(CH_STANDARD, "Alerts", NotificationManager.IMPORTANCE_DEFAULT, true, true, "Scanner alerts with sound."),
            ch(CH_VIBRATE, "Alerts (vibrate only)", NotificationManager.IMPORTANCE_DEFAULT, false, true, "Scanner alerts without sound."),
            ch(CH_SILENT, "Alerts (silent)", NotificationManager.IMPORTANCE_LOW, false, false, "Scanner alerts without sound or vibration."),
        ))
    }

    fun channelFor(sev: Severity, s: AlertSettings): String = when {
        s.sound && sev == Severity.CRITICAL -> CH_CRITICAL
        s.sound -> CH_STANDARD
        s.vibrate -> CH_VIBRATE
        else -> CH_SILENT
    }

    /**
     * Test notification (owner 2026-12-10): posts one sample notification on the same channel a real alert would use,
     * so the owner can hear the sound / feel the vibration chosen in Settings. Returns a short status (English source).
     */
    fun sendTest(ctx: Context, s: AlertSettings, critical: Boolean): String {
        if (!canNotify(ctx)) return "Notifications are blocked in Android settings for this app."
        ensureChannels(ctx)
        val sev = if (critical) Severity.CRITICAL else Severity.WARNING
        val n = NotificationCompat.Builder(ctx, channelFor(sev, s))
            .setSmallIcon(R.drawable.ic_stat_alert)
            .setContentTitle(nz.nst.nasdaqscanner.core.I18n.t(if (critical) "Test: critical alert" else "Test: alert"))
            .setContentText(nz.nst.nasdaqscanner.core.I18n.t("This is a test notification. No stock alert."))
            .setPriority(if (critical) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .setContentIntent(openIntent(ctx, null, TEST_ID))
            .build()
        return try { NotificationManagerCompat.from(ctx).notify(TEST_ID, n); "Test notification sent" }
        catch (e: SecurityException) { "Notifications are blocked in Android settings for this app." }
    }
    private const val TEST_ID = 7399

    /** Turns the periodic job on/off to match the settings (idempotent). */
    fun sync(ctx: Context, s: AlertSettings, loggedIn: Boolean) {
        val js = ctx.getSystemService(JobScheduler::class.java) ?: return
        if (!s.notificationsEnabled || !loggedIn) { js.cancel(JOB_ID); return }
        ensureChannels(ctx)
        if (js.getPendingJob(JOB_ID) != null) return
        js.schedule(JobInfo.Builder(JOB_ID, ComponentName(ctx, AlertCheckJob::class.java))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPeriodic(PERIOD_MS)
            .setPersisted(true)
            .build())
    }

    fun openIntent(ctx: Context, symbol: String?, requestCode: Int): PendingIntent {
        val i = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
            symbol?.let { putExtra(EXTRA_SYMBOL, it) }
        }
        return PendingIntent.getActivity(ctx, requestCode, i, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    private fun d(a: Alert, k: String): String? =
        (a.details?.get(k) as? kotlinx.serialization.json.JsonPrimitive)?.content?.takeIf { it != "null" }

    /** "⚠ AAA: HOLD → SELL (REDUCE) · \$12.30 · strength 68 · risk High · EXPERIMENTAL" */
    fun ideaTitle(a: Alert, sev: Severity): String {
        val prev = d(a, "previous") ?: "?"; val new = d(a, "new") ?: "?"
        val st = if (AlertRules.ideaTransition(a) == "strength_change") "$new strength ${d(a, "previous_strength")?.toDoubleOrNull()?.toInt()} → ${d(a, "strength")?.toDoubleOrNull()?.toInt()}"
                 else (if (prev == "NONE") "new $new" else "$prev → $new") + (d(a, "action")?.let { " ($it)" } ?: "")
        val px = d(a, "price")?.toDoubleOrNull()?.let { " · \$" + Fmt.num(it) } ?: ""
        val risk = d(a, "risk_level")?.let { " · risk ${it.lowercase()}" } ?: ""
        val v = if (AlertRules.ideaValidated(a)) "VALIDATED" else "EXPERIMENTAL"
        return "${if (sev == Severity.CRITICAL) "⚠ " else ""}${a.symbol}: $st$px$risk · $v"
    }

    fun title(a: Alert, sev: Severity): String = when (a.kind) {
        "intraday_volume" -> "${if (sev == Severity.CRITICAL) "⚠ " else ""}${a.symbol}: unusual volume (slot RVOL ${Fmt.ratio(AlertRules.rvolSlot(a))})"
        "daily_candidate" -> "${a.symbol}: daily scanner candidate"
        "setup" -> "${a.symbol}: ${nz.nst.nasdaqscanner.core.States.info(AlertRules.setupState(a))?.label ?: "research state changed"}"
        "idea" -> ideaTitle(a, sev)
        else -> "${a.symbol}: ${a.kind.replace('_', ' ')}"
    }

    /**
     * One monitoring pass (also used by "Check now" in Settings). Returns a short, secret-free status line.
     * The first pass only records the newest id, so enabling never floods the phone with old alerts.
     */
    @SuppressLint("MissingPermission")   // checked by canNotify() just before; SecurityException also caught
    fun runOnce(ctx: Context): String {
        val prefs = Prefs(ctx)
        nz.nst.nasdaqscanner.core.I18n.lang = prefs.language
        val s = loadSettings(prefs)
        val token = TokenStore(ctx).get() ?: return "signed out".also { prefs.lastMonitorResult = it }
        val api = ScannerApi(BuildConfig.BACKEND_URL, { token })
        val res = runBlocking { api.alerts(limit = 100) }
        val now = Instant.now()
        prefs.lastMonitorRun = now.epochSecond
        val msg = when (res) {
            is ApiResult.Success -> {
                val alerts = res.value.alerts
                val maxId = alerts.maxOfOrNull { it.id } ?: 0L
                val last = prefs.lastNotifiedId
                if (last < 0) { prefs.lastNotifiedId = maxId; "ready (baseline set)" } else {
                    val fresh = AlertRules.newSince(alerts, last)
                    var sent = 0
                    val at = prefs.lastNotifiedAt.toMutableMap()
                    val local = now.atZone(ZoneId.of("Pacific/Auckland")).toLocalTime()
                    val allowed = canNotify(ctx)
                    if (allowed) ensureChannels(ctx)
                    for (a in fresh) {
                        if (AlertRules.skipReason(a, s, local, now.epochSecond, prefs.watchlistCache, at) != null) continue
                        if (!allowed) continue
                        val sev = AlertRules.severity(a)
                        val n = NotificationCompat.Builder(ctx, channelFor(sev, s))
                            .setSmallIcon(R.drawable.ic_stat_alert)
                            .setContentTitle(nz.nst.nasdaqscanner.core.I18n.t(title(a, sev)))
                            .setContentText(nz.nst.nasdaqscanner.core.I18n.t((if (a.kind == "idea") (d(a, "reason")?.take(80)?.plus(" · ") ?: "") +
                                "data ${d(a, "data_delay_min")?.toDoubleOrNull()?.toInt() ?: "?"} min old · " else "") +
                                "${Fmt.bothZones(a.createdAt, ZoneId.of("Pacific/Auckland"))} · delayed SIP, not realtime"))
                            .setCategory(NotificationCompat.CATEGORY_RECOMMENDATION)
                            .setPriority(if (sev == Severity.CRITICAL) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
                            .setAutoCancel(true)
                            .setGroup("nsv2_alerts")
                            .setContentIntent(openIntent(ctx, a.symbol, (a.id % Int.MAX_VALUE).toInt()))
                            .build()
                        try {
                            NotificationManagerCompat.from(ctx).notify((a.id % Int.MAX_VALUE).toInt(), n)
                            at[a.symbol] = now.epochSecond; sent++
                        } catch (e: SecurityException) { /* permission revoked meanwhile */ }
                    }
                    prefs.lastNotifiedAt = at
                    if (maxId > last) prefs.lastNotifiedId = maxId
                    if (!allowed && fresh.isNotEmpty()) "notifications blocked by Android settings" else "ok: ${fresh.size} new, $sent notified"
                }
            }
            ApiResult.Unauthorized -> "token rejected — sign in again"
            is ApiResult.Offline -> "offline"
            is ApiResult.Failure -> "server error ${res.httpCode ?: ""}".trim()
        }
        prefs.lastMonitorResult = msg
        return msg
    }
}

/** JobScheduler entry point: runs [AlertMonitor.runOnce] off the main thread. */
class AlertCheckJob : JobService() {
    @Volatile private var worker: Thread? = null
    override fun onStartJob(params: JobParameters?): Boolean {
        worker = thread(name = "nsv2-alert-check", isDaemon = true) {
            try { AlertMonitor.runOnce(applicationContext) } catch (e: Exception) {
                Prefs(applicationContext).lastMonitorResult = "error: ${e.javaClass.simpleName}"
            } finally { jobFinished(params, false) }
        }
        return true
    }
    override fun onStopJob(params: JobParameters?): Boolean { worker?.interrupt(); return true }
}
