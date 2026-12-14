package dev.senvor.ember.data

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/**
 * Smart offline: keeps today's Daily Mix and your On repeat songs downloaded,
 * so they play without internet. Runs in the background a few times a day
 * (on Wi-Fi only unless you allow mobile data), uses the normal download
 * path, and stays under the storage cap by removing its own old downloads.
 */
class OfflineWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val s = Store.current
        if (!s.autoOffline) return@withContext Result.success()
        val cap = s.offlineCapMb * 1024L * 1024L
        val want = (runCatching { Py.dailyMix() }.getOrDefault(emptyList()).take(30) +
            runCatching { Py.topSongs() }.getOrDefault(emptyList()))
            .distinctBy { it.id }
        if (want.isEmpty()) return@withContext Result.retry()
        val keep = want.map { it.id }.toSet()
        Downloads.cleanupAuto(keep, cap)
        var used = Downloads.autoBytes()
        for (t in want) {
            if (isStopped) break
            if (t.id in Downloads.saved.value) continue
            if (used >= cap) break
            if (Downloads.downloadNow(t, auto = true)) {
                used += Downloads.fileFor(t.id)?.length() ?: 0L
            }
        }
        Downloads.cleanupAuto(keep, cap)
        Result.success()
    }

    companion object {
        private const val NAME = "ember-smart-offline"

        private fun constraints(): Constraints = Constraints.Builder()
            .setRequiredNetworkType(if (Store.current.offlineWifiOnly) NetworkType.UNMETERED else NetworkType.CONNECTED)
            .setRequiresBatteryNotLow(true)
            .setRequiresStorageNotLow(true)
            .build()

        /** Call at start-up and whenever the Smart offline settings change. */
        fun schedule(context: Context, runNow: Boolean = false) {
            val wm = WorkManager.getInstance(context)
            if (!Store.current.autoOffline) {
                wm.cancelUniqueWork(NAME)
                return
            }
            val periodic = PeriodicWorkRequestBuilder<OfflineWorker>(8, TimeUnit.HOURS)
                .setConstraints(constraints())
                .setInitialDelay(15, TimeUnit.MINUTES)
                .build()
            wm.enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.UPDATE, periodic)
            if (runNow) {
                wm.enqueueUniqueWork("$NAME-now", ExistingWorkPolicy.REPLACE,
                    OneTimeWorkRequestBuilder<OfflineWorker>().setConstraints(constraints()).build())
            }
        }
    }
}
