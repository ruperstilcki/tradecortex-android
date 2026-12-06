package app.tradecortex

import android.app.Application
import app.tradecortex.notify.EventsWorker
import app.tradecortex.notify.Notifications

class TradeCortexApp : Application() {

    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
        AppLocale.applyFirstRunDefault(this, container.settings)
        Notifications.createChannels(this)
        if (container.settings.sessionToken != null) EventsWorker.schedule(this)
    }
}
