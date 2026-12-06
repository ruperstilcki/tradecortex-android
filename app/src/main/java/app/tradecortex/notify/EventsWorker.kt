package app.tradecortex.notify

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import app.tradecortex.TradeCortexApp
import app.tradecortex.data.ApiException
import java.util.concurrent.TimeUnit

/**
 * Every 30 minutes: new server events (trades, agent stopped or paused, no AI model) become
 * notifications (SPEC §13). The first run only remembers where "now" is, so old events never flood in.
 */
class EventsWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val container = (applicationContext as TradeCortexApp).container
        val settings = container.settings
        if (settings.sessionToken == null || !container.api.configured) return Result.success()
        return try {
            var after = settings.lastEventId
            if (after <= 0) {
                settings.lastEventId = container.trading.events(0).latestId.coerceAtLeast(1)
                return Result.success()
            }
            repeat(MAX_PAGES) {
                val page = container.trading.events(after)
                if (page.items.isEmpty()) {
                    if (page.latestId < after) settings.lastEventId = page.latestId.coerceAtLeast(1)
                    return Result.success()
                }
                for (event in page.items) {
                    Notifications.show(applicationContext, event, settings.notifyTrades, settings.notifyAgent)
                    after = event.id
                }
                settings.lastEventId = after
            }
            Result.success()
        } catch (e: ApiException) {
            when {
                e.status == 0 -> Result.retry()
                e.status == 401 || e.status == 403 -> Result.success() // signed out, blocked or not approved yet
                else -> Result.retry()
            }
        }
    }

    companion object {
        private const val NAME = "events"
        private const val MAX_PAGES = 4

        fun schedule(context: Context) {
            val request = PeriodicWorkRequestBuilder<EventsWorker>(30, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }

        fun cancel(context: Context) {
            WorkManager.getInstance(context).cancelUniqueWork(NAME)
        }
    }
}
