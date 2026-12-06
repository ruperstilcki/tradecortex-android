package app.tradecortex

import android.app.Application
import app.tradecortex.data.AdminRepository
import app.tradecortex.data.ApiClient
import app.tradecortex.data.AuthRepository
import app.tradecortex.data.LlmRepository
import app.tradecortex.data.Settings
import app.tradecortex.data.TradingRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/** Manual dependency container; one instance per process, owned by [TradeCortexApp]. */
class AppContainer(val application: Application) {

    /** For work that must outlive a screen (sign-out). */
    val applicationScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)

    val settings = Settings(application)
    val api by lazy { ApiClient(BuildConfig.API_BASE_URL, settings) }
    val auth by lazy { AuthRepository(application, api, settings, BuildConfig.GOOGLE_WEB_CLIENT_ID) }
    val trading by lazy { TradingRepository(api) }
    val llm by lazy { LlmRepository(api) }
    val admin by lazy { AdminRepository(api) }
}
