package dev.senvor.ember.data

import dev.senvor.ember.BuildConfig
import dev.senvor.ember.net.Http
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Request
import org.json.JSONObject

/** Checks GitHub Releases for a newer Ember APK, like updater.py does on desktop. */
object Updater {
    data class Update(val tag: String, val apkUrl: String, val page: String)

    private const val API = "https://api.github.com/repos/Senvor/Ember/releases/latest"

    suspend fun check(): Update? = withContext(Dispatchers.IO) {
        runCatching {
            val req = Request.Builder().url(API)
                .header("User-Agent", "Ember-Android/${BuildConfig.VERSION_NAME}")
                .header("Accept", "application/vnd.github+json")
                .build()
            Http.client.newCall(req).execute().use { r ->
                if (!r.isSuccessful) return@use null
                val rel = JSONObject(r.body!!.string())
                val tag = rel.optString("tag_name")
                if (ver(tag) <= ver(BuildConfig.VERSION_NAME)) return@use null
                val assets = rel.optJSONArray("assets")
                val apk = (0 until (assets?.length() ?: 0)).map { assets!!.getJSONObject(it) }
                    .firstOrNull { it.optString("name").lowercase().endsWith(".apk") }
                    ?: return@use null
                Update(tag, apk.optString("browser_download_url"), rel.optString("html_url"))
            }
        }.getOrNull()
    }

    private fun ver(tag: String): Int = tag.trimStart('v', 'V').split(".")
        .map { it.toIntOrNull() ?: 0 }
        .let { (it.getOrElse(0) { 0 } * 10000) + (it.getOrElse(1) { 0 } * 100) + it.getOrElse(2) { 0 } }
}
