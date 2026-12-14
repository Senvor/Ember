package dev.senvor.ember.playback

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapShader
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import android.view.KeyEvent
import android.widget.RemoteViews
import androidx.core.graphics.drawable.toBitmap
import androidx.media3.common.util.UnstableApi
import androidx.media3.session.MediaButtonReceiver
import coil.imageLoader
import coil.request.ImageRequest
import coil.request.SuccessResult
import dev.senvor.ember.EmberApp
import dev.senvor.ember.R
import dev.senvor.ember.data.Store
import dev.senvor.ember.data.Track
import dev.senvor.ember.ui.MainActivity
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/**
 * The home-screen widget: cover, title, artist, previous / play-pause / next,
 * in Ember's dark + orange. The playback service redraws it whenever the song
 * or play state changes; the buttons go through Media3's media button receiver,
 * so they work even when Ember isn't open.
 */
@UnstableApi
class EmberWidget : AppWidgetProvider() {

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val t = last ?: runCatching { Store.loadQueue()?.let { it.tracks[it.index] } }.getOrNull()
        render(context, t, lastPlaying, lastArt?.takeIf { lastArtFor == t?.id })
        if (t != null && lastArtFor != t.id) loadArt(context, t, lastPlaying)
    }

    companion object {
        @Volatile private var last: Track? = null
        @Volatile private var lastPlaying = false
        @Volatile private var lastArt: Bitmap? = null
        @Volatile private var lastArtFor: String? = null

        /** Called by the playback service. Cheap when nothing changed. */
        fun update(context: Context, t: Track?, playing: Boolean) {
            val ctx = context.applicationContext
            val ids = AppWidgetManager.getInstance(ctx)
                .getAppWidgetIds(ComponentName(ctx, EmberWidget::class.java))
            if (ids.isEmpty()) { last = t; lastPlaying = playing; return }
            if (t?.id == last?.id && playing == lastPlaying && (t == null || lastArtFor == t.id)) return
            last = t; lastPlaying = playing
            render(ctx, t, playing, lastArt?.takeIf { t != null && lastArtFor == t.id })
            if (t != null && lastArtFor != t.id) loadArt(ctx, t, playing)
        }

        private fun loadArt(ctx: Context, t: Track, playing: Boolean) {
            EmberApp.instance.scope.launch(Dispatchers.IO) {
                val bmp = runCatching {
                    val req = ImageRequest.Builder(ctx).data(t.smallArt).size(192).allowHardware(false).build()
                    (ctx.imageLoader.execute(req) as? SuccessResult)?.drawable?.toBitmap(192, 192)
                }.getOrNull()?.let(::rounded) ?: return@launch
                if (last?.id != t.id) return@launch
                lastArt = bmp; lastArtFor = t.id
                render(ctx, t, lastPlaying, bmp)
            }
        }

        private fun rounded(src: Bitmap): Bitmap {
            val out = Bitmap.createBitmap(src.width, src.height, Bitmap.Config.ARGB_8888)
            val p = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                shader = BitmapShader(src, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP)
            }
            val r = src.width * 0.12f
            Canvas(out).drawRoundRect(RectF(0f, 0f, src.width.toFloat(), src.height.toFloat()), r, r, p)
            return out
        }

        private fun button(ctx: Context, key: Int): PendingIntent {
            val i = Intent(Intent.ACTION_MEDIA_BUTTON)
                .setComponent(ComponentName(ctx, MediaButtonReceiver::class.java))
                .putExtra(Intent.EXTRA_KEY_EVENT, KeyEvent(KeyEvent.ACTION_DOWN, key))
            return PendingIntent.getBroadcast(ctx, key, i,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }

        private fun render(ctx: Context, t: Track?, playing: Boolean, art: Bitmap?) {
            val v = RemoteViews(ctx.packageName, R.layout.widget_player)
            v.setTextViewText(R.id.widget_title, t?.title ?: "Ember")
            v.setTextViewText(R.id.widget_artist, t?.artist ?: "Tap to start some music")
            if (art != null) v.setImageViewBitmap(R.id.widget_cover, art)
            else v.setImageViewResource(R.id.widget_cover, R.drawable.widget_cover)
            v.setImageViewResource(R.id.widget_play, if (playing) R.drawable.ic_w_pause else R.drawable.ic_w_play)
            v.setContentDescription(R.id.widget_play, if (playing) "Pause" else "Play")
            val open = PendingIntent.getActivity(ctx, 0,
                Intent(ctx, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            v.setOnClickPendingIntent(R.id.widget_root, open)
            v.setOnClickPendingIntent(R.id.widget_prev, button(ctx, KeyEvent.KEYCODE_MEDIA_PREVIOUS))
            v.setOnClickPendingIntent(R.id.widget_play, button(ctx, KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE))
            v.setOnClickPendingIntent(R.id.widget_next, button(ctx, KeyEvent.KEYCODE_MEDIA_NEXT))
            runCatching {
                AppWidgetManager.getInstance(ctx)
                    .updateAppWidget(ComponentName(ctx, EmberWidget::class.java), v)
            }
        }
    }
}
