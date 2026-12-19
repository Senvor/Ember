package dev.senvor.ember.data

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import dev.senvor.ember.BuildConfig
import dev.senvor.ember.net.Http
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.io.IOException

/** Checks GitHub Releases for a newer Ember APK, like updater.py does on desktop. */
object Updater {
    data class Update(val tag: String, val apkUrl: String, val page: String)

    /** The APK that arrived is shorter (or longer) than GitHub said; it was deleted. */
    class IncompleteDownload(got: Long, want: Long) :
        IOException("Download was cut off ($got of $want bytes)")

    private const val API = "https://api.github.com/repos/Senvor/Ember/releases/latest"

    suspend fun check(): Update? = runCatching { checkOrThrow() }.getOrNull()

    /** Like [check], but a failed check (no internet, GitHub down) throws instead of
     *  looking the same as "you're up to date". */
    suspend fun checkOrThrow(): Update? = withContext(Dispatchers.IO) {
        run {
            val req = Request.Builder().url(API)
                .header("User-Agent", "Ember-Android/${BuildConfig.VERSION_NAME}")
                .header("Accept", "application/vnd.github+json")
                .build()
            Http.client.newCall(req).execute().use { r ->
                if (!r.isSuccessful) error("GitHub answered ${r.code}")
                val rel = JSONObject(r.body!!.string())
                val tag = rel.optString("tag_name")
                if (ver(tag) <= ver(BuildConfig.VERSION_NAME)) return@use null
                val assets = rel.optJSONArray("assets")
                val apk = (0 until (assets?.length() ?: 0)).map { assets!!.getJSONObject(it) }
                    .firstOrNull { it.optString("name").lowercase().endsWith(".apk") }
                    ?: return@use null
                Update(tag, apk.optString("browser_download_url"), rel.optString("html_url"))
            }
        }
    }

    private fun ver(tag: String): Int = tag.trimStart('v', 'V').split(".")
        .map { it.toIntOrNull() ?: 0 }
        .let { (it.getOrElse(0) { 0 } * 10000) + (it.getOrElse(1) { 0 } * 100) + it.getOrElse(2) { 0 } }

    /** Downloads the APK into the app's cache, reporting progress from 0 to 1. */
    suspend fun download(ctx: Context, u: Update, progress: (Float) -> Unit): File = withContext(Dispatchers.IO) {
        val dir = File(ctx.cacheDir, "updates").apply { mkdirs(); listFiles()?.forEach { it.delete() } }
        val out = File(dir, "Ember-${u.tag}.apk")
        val req = Request.Builder().url(u.apkUrl)
            .header("User-Agent", "Ember-Android/${BuildConfig.VERSION_NAME}").build()
        try {
            Http.client.newCall(req).execute().use { r ->
                if (!r.isSuccessful) error("Download failed (${r.code})")
                val body = r.body!!
                val total = body.contentLength().takeIf { it > 0 } ?: -1L
                var done = 0L
                body.byteStream().use { input ->
                    out.outputStream().use { o ->
                        val buf = ByteArray(64 * 1024)
                        while (true) {
                            val n = input.read(buf); if (n < 0) break
                            o.write(buf, 0, n); done += n
                            if (total > 0) progress(done.toFloat() / total)
                        }
                    }
                }
                // Like updater.py on desktop: never hand a cut-off APK to the installer.
                if (total > 0 && (done != total || out.length() != total)) throw IncompleteDownload(done, total)
            }
        } catch (e: Throwable) {
            out.delete()
            throw e
        }
        out
    }

    /** Android has to allow Ember to install apps once; this opens that switch. */
    fun canInstall(ctx: Context): Boolean =
        Build.VERSION.SDK_INT < 26 || ctx.packageManager.canRequestPackageInstalls()

    fun openInstallPermission(ctx: Context) {
        ctx.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
            Uri.parse("package:${ctx.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** Hands the APK to Android's installer, which shows its own Update screen. */
    fun install(ctx: Context, apk: File) {
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.files", apk)
        ctx.startActivity(Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
