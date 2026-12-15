package dev.senvor.ember

import android.app.Application
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import dev.senvor.ember.data.Connectivity
import dev.senvor.ember.data.Downloads
import dev.senvor.ember.data.Likes
import dev.senvor.ember.data.OfflineWorker
import dev.senvor.ember.data.Py
import dev.senvor.ember.data.Store
import dev.senvor.ember.net.Http
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

class EmberApp : Application() {
    /** Work that should outlive a screen, like downloads. */
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    override fun onCreate() {
        super.onCreate()
        instance = this
        // An update APK has done its job once the app starts again, so don't leave it taking space.
        Thread { runCatching { java.io.File(cacheDir, "updates").deleteRecursively() } }.start()
        Http.init(this)
        Connectivity.start(this)
        Store.init(this)
        Downloads.init(this)
        if (!Python.isStarted()) Python.start(AndroidPlatform(this))
        Py.setup(this)
        // Starting the desktop code imports ytmusicapi; do it off the main thread
        // so the first frame isn't held up.
        scope.launch(Dispatchers.IO) {
            Py.warmUp()
            Likes.load()
            Py.lastfmFlush()  // scrobbles that couldn't be sent last time
        }
        runCatching { OfflineWorker.schedule(this) }
    }

    companion object {
        lateinit var instance: EmberApp
            private set
    }
}
