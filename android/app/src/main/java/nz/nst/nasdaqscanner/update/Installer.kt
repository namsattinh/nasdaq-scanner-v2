package nz.nst.nasdaqscanner.update

import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import java.io.File
import java.security.MessageDigest

/**
 * Android side of the in-app update: the APK is downloaded and checksum-verified by core `AppUpdate`, then
 * handed to the system package installer through a private FileProvider. Android itself refuses an APK that
 * is not signed with the same key as the installed app; [sameSigner] checks that first for a clear message.
 */
object Installer {
    fun dir(ctx: Context) = File(ctx.cacheDir, "updates")
    fun apkFile(ctx: Context, version: String) = File(dir(ctx), "nasdaq-scanner-$version.apk")

    /** Old downloads are removed once they are not newer than the running app. */
    fun cleanup(ctx: Context) { try { dir(ctx).listFiles()?.forEach { it.delete() } } catch (e: Exception) { } }

    /** Android 8+: the user must allow "Install unknown apps" for this app once. */
    fun canInstall(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O || ctx.packageManager.canRequestPackageInstalls()

    fun openInstallPermissionSettings(ctx: Context) {
        val i = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:" + ctx.packageName))
        else Intent(Settings.ACTION_SECURITY_SETTINGS)
        ctx.startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun signerDigests(info: PackageInfo?): Set<String> {
        if (info == null) return emptySet()
        @Suppress("DEPRECATION")
        val sigs = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.signingInfo?.apkContentsSigners else info.signatures
        return sigs.orEmpty().map { s ->
            MessageDigest.getInstance("SHA-256").digest(s.toByteArray()).joinToString("") { "%02x".format(it) }
        }.toSet()
    }

    /** true / false when both signers could be read; null if Android could not read them (installer decides). */
    fun sameSigner(ctx: Context, apk: File): Boolean? = try {
        @Suppress("DEPRECATION")
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES
        val mine = signerDigests(ctx.packageManager.getPackageInfo(ctx.packageName, flags))
        val theirs = signerDigests(ctx.packageManager.getPackageArchiveInfo(apk.absolutePath, flags))
        if (mine.isEmpty() || theirs.isEmpty()) null else mine == theirs
    } catch (e: Exception) { null }

    /** Opens the system installer for [apk]; it shows "Update" and keeps all app data. */
    fun launch(ctx: Context, apk: File) {
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".updates", apk)
        val i = Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        ctx.startActivity(i)
    }
}
