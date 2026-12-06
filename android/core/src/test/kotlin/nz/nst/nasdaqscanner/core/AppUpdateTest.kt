package nz.nst.nasdaqscanner.core

import kotlinx.coroutines.test.runTest
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files
import java.security.MessageDigest

class AppUpdateTest {
    private val ghJson = """[
      {"tag_name":"v0.14.6","draft":false,"prerelease":false,"published_at":"2026-12-06T06:00:00Z"},
      {"tag_name":"android-v0.10.0","draft":true,"prerelease":false},
      {"tag_name":"android-v0.9.9","draft":false,"prerelease":true},
      {"tag_name":"android-v0.9.4","draft":false,"prerelease":false,"published_at":"2026-12-06T04:09:14Z"},
      {"tag_name":"android-v0.9.10","draft":false,"prerelease":false,"published_at":"2026-12-07T00:00:00Z"},
      {"tag_name":"android-vbad","draft":false}
    ]"""

    @Test fun parsesNewestPublishedAndroidRelease() {
        val r = AppUpdate.parseGitHub(ghJson)!!
        assertEquals("0.9.10", r.latestVersion)                       // numeric, not string order
        assertEquals("2026-12-07", r.releasedAt)
        assertEquals("https://github.com/namsattinh/nasdaq-scanner-v2/releases/tag/android-v0.9.10", r.releaseUrl)
        assertEquals("https://github.com/namsattinh/nasdaq-scanner-v2/releases/download/android-v0.9.10/nasdaq-scanner-0.9.10.apk",
            Versions.apkUrl(r))
        assertNull(AppUpdate.parseGitHub("not json"))
        assertNull(AppUpdate.parseGitHub("""{"message":"API rate limit exceeded"}"""))
        assertNull(AppUpdate.parseGitHub("[]"))
    }

    @Test fun mergeKeepsNewerAndServerOnlyFields() {
        val server = AndroidRelease("0.9.3", "2026-12-06", Versions.RELEASE_URL_PREFIX + "tag/android-v0.9.3",
            minSupportedVersion = "0.1.0", signingCertSha256Prefix = "cab36a68", notes = listOf("old"))
        val gh = AndroidRelease("0.9.4", "2026-12-06", Versions.RELEASE_URL_PREFIX + "tag/android-v0.9.4")
        val m = AppUpdate.merge(server, gh)!!
        assertEquals("0.9.4", m.latestVersion); assertEquals("0.1.0", m.minSupportedVersion)
        assertEquals("cab36a68", m.signingCertSha256Prefix); assertTrue(m.notes.isEmpty())
        assertEquals(Versions.Status.UPDATE_AVAILABLE, Versions.status("0.9.3", m))
        assertEquals(server, AppUpdate.merge(server, gh.copy(latestVersion = "0.9.2")))
        assertEquals(gh, AppUpdate.merge(null, gh)); assertEquals(server, AppUpdate.merge(server, null))
    }

    @Test fun parsesSha256SumLine() {
        val h = "3de79461e686314247174108093f83a37c0465d6e19265a1e5d8a145e5fb0edd"
        assertEquals(h, AppUpdate.parseSha256("$h  nasdaq-scanner-0.9.4.apk\n"))
        assertEquals(h, AppUpdate.parseSha256(h.uppercase()))
        assertNull(AppUpdate.parseSha256("<html>Not Found</html>"))
    }

    private fun hex(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    @Test fun downloadVerifiesChecksum() = runTest {
        val apk = ByteArray(200_000) { (it % 251).toByte() }
        val dir = Files.createTempDirectory("upd").toFile()
        MockWebServer().use { s ->
            s.enqueue(MockResponse().setBody("${hex(apk)}  x.apk\n"))
            s.enqueue(MockResponse().setBody(Buffer().write(apk)))
            val url = s.url("/x.apk").toString()
            var last = 0L
            val r = AppUpdate.download(OkHttpClient(), url, File(dir, "x.apk"), allowAnyUrlForTests = true) { d, _ -> last = d }
            assertTrue(r is AppUpdate.Result.Ok)
            assertEquals(apk.size.toLong(), last)
            assertTrue(File(dir, "x.apk").readBytes().contentEquals(apk))
            assertEquals("/x.apk.sha256", s.takeRequest().path)
        }
        MockWebServer().use { s ->                                     // tampered file is rejected and not kept
            s.enqueue(MockResponse().setBody("${"0".repeat(64)}  y.apk\n"))
            s.enqueue(MockResponse().setBody(Buffer().write(apk)))
            val r = AppUpdate.download(OkHttpClient(), s.url("/y.apk").toString(), File(dir, "y.apk"), allowAnyUrlForTests = true)
            assertTrue(r is AppUpdate.Result.Failed && r.reason.contains("checksum"))
            assertTrue(!File(dir, "y.apk").exists() && !File(dir, "y.apk.part").exists())
        }
        MockWebServer().use { s ->
            s.enqueue(MockResponse().setResponseCode(404))
            val r = AppUpdate.download(OkHttpClient(), s.url("/z.apk").toString(), File(dir, "z.apk"), allowAnyUrlForTests = true)
            assertTrue(r is AppUpdate.Result.Failed)
        }
    }

    @Test fun rejectsForeignUrls() = runTest {
        val dir = Files.createTempDirectory("upd2").toFile()
        val r = AppUpdate.download(OkHttpClient(), "https://evil.example/nasdaq-scanner-0.9.4.apk", File(dir, "a.apk"))
        assertTrue(r is AppUpdate.Result.Failed && r.reason.contains("official"))
    }
}
