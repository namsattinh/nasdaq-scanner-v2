package nz.nst.nasdaqscanner.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonPrimitive
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * In-app update without depending on the backend (owner 2026-12-06: the update check must always see a new APK).
 *
 * 1. [fetchLatestFromGitHub] reads the PUBLIC GitHub releases list of this repository directly (no token). The
 *    backend's /api/app/latest is still asked; [merge] keeps whichever is newer, so a stale server cache or an
 *    unreachable server never hides a release, and a GitHub rate limit never hides one either.
 * 2. [download] fetches the signed APK of that release, verifies it against the release's published
 *    `.apk.sha256`, and only then hands it to Android's installer (which itself refuses an APK signed by a
 *    different key). Only this repository's `releases/download/android-vX.Y.Z/` URLs are accepted.
 */
object AppUpdate {
    const val RELEASES_API = "https://api.github.com/repos/namsattinh/nasdaq-scanner-v2/releases?per_page=15"
    const val MAX_APK_BYTES = 80L * 1024 * 1024

    private val json = Json { ignoreUnknownKeys = true }

    /** Newest published (non-draft, non-prerelease) `android-vX.Y.Z` release in a GitHub releases JSON array. */
    fun parseGitHub(body: String): AndroidRelease? {
        val arr = try { json.parseToJsonElement(body) as? JsonArray } catch (e: Exception) { null } ?: return null
        return arr.mapNotNull { el ->
            val o = el as? JsonObject ?: return@mapNotNull null
            val tag = o["tag_name"]?.jsonPrimitive?.contentOrNull ?: return@mapNotNull null
            if (o["draft"]?.jsonPrimitive?.booleanOrNull == true || o["prerelease"]?.jsonPrimitive?.booleanOrNull == true) return@mapNotNull null
            if (!tag.startsWith("android-v")) return@mapNotNull null
            val v = tag.removePrefix("android-v")
            if (Versions.parse(v) == null) return@mapNotNull null
            AndroidRelease(latestVersion = v,
                releasedAt = o["published_at"]?.jsonPrimitive?.contentOrNull?.take(10),
                releaseUrl = Versions.RELEASE_URL_PREFIX + "tag/" + tag)
        }.maxWithOrNull { a, b -> Versions.compare(a.latestVersion, b.latestVersion) ?: 0 }
    }

    /** The newer of the two; server-only fields (minimum supported version, signing prefix, notes) are kept. */
    fun merge(server: AndroidRelease?, github: AndroidRelease?): AndroidRelease? {
        if (github == null) return server
        if (server == null) return github
        val c = Versions.compare(github.latestVersion, server.latestVersion) ?: return server
        if (c <= 0) return server
        return server.copy(latestVersion = github.latestVersion, releasedAt = github.releasedAt,
            releaseUrl = github.releaseUrl, notes = emptyList())
    }

    suspend fun fetchLatestFromGitHub(client: OkHttpClient, url: String = RELEASES_API): AndroidRelease? =
        withContext(Dispatchers.IO) {
            try {
                client.newCall(Request.Builder().url(url).header("Accept", "application/vnd.github+json").get().build())
                    .execute().use { r -> if (r.isSuccessful) parseGitHub(r.body?.string().orEmpty()) else null }
            } catch (e: IOException) { null } catch (e: IllegalArgumentException) { null }
        }

    /** First token of a `sha256sum` line if it is 64 hex characters (lower-cased). */
    fun parseSha256(text: String): String? =
        text.trim().split(Regex("\\s+")).firstOrNull()?.lowercase()?.takeIf { it.matches(Regex("[0-9a-f]{64}")) }

    fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(64 * 1024)
            while (true) { val n = input.read(buf); if (n < 0) break; md.update(buf, 0, n) }
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    sealed interface Result {
        data class Ok(val file: File, val sha256: String) : Result
        data class Failed(val reason: String) : Result
    }

    /**
     * Downloads [apkUrl] into [dest] (via a temporary file) and checks it against `apkUrl + ".sha256"`.
     * [allowAnyUrlForTests] is only for the local test server; production URLs must be this repository's APK assets.
     */
    suspend fun download(client: OkHttpClient, apkUrl: String, dest: File, allowAnyUrlForTests: Boolean = false,
                         onProgress: (Long, Long) -> Unit = { _, _ -> }): Result = withContext(Dispatchers.IO) {
        if (!allowAnyUrlForTests && !(apkUrl.startsWith(Versions.RELEASE_URL_PREFIX + "download/android-v") && apkUrl.endsWith(".apk")))
            return@withContext Result.Failed("not an official release link")
        val http = client.newBuilder().readTimeout(60, TimeUnit.SECONDS).callTimeout(15, TimeUnit.MINUTES).build()
        val tmp = File(dest.parentFile, dest.name + ".part")
        try {
            dest.parentFile?.mkdirs()
            val expected = http.newCall(Request.Builder().url("$apkUrl.sha256").get().build()).execute().use { r ->
                if (!r.isSuccessful) return@withContext Result.Failed("checksum not found (HTTP ${r.code})")
                parseSha256(r.body?.string().orEmpty())
            } ?: return@withContext Result.Failed("checksum file is invalid")
            http.newCall(Request.Builder().url(apkUrl).get().build()).execute().use { r ->
                if (!r.isSuccessful) return@withContext Result.Failed("download failed (HTTP ${r.code})")
                val body = r.body ?: return@withContext Result.Failed("empty download")
                val total = body.contentLength()
                if (total > MAX_APK_BYTES) return@withContext Result.Failed("file too large")
                tmp.outputStream().use { out ->
                    body.byteStream().use { input ->
                        val buf = ByteArray(64 * 1024); var done = 0L
                        while (true) {
                            val n = input.read(buf); if (n < 0) break
                            done += n
                            if (done > MAX_APK_BYTES) return@withContext Result.Failed("file too large")
                            out.write(buf, 0, n); onProgress(done, total)
                        }
                    }
                }
            }
            val actual = sha256(tmp)
            if (actual != expected) return@withContext Result.Failed("checksum mismatch: file rejected")
            if (dest.exists()) dest.delete()
            if (!tmp.renameTo(dest)) return@withContext Result.Failed("could not save the file")
            Result.Ok(dest, actual)
        } catch (e: IOException) {
            Result.Failed("network error (${e.javaClass.simpleName})")
        } finally {
            tmp.delete()
        }
    }
}
