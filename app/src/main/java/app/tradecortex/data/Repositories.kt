package app.tradecortex.data

import io.ktor.client.request.parameter
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Agent settings, portfolio and what the agent did (SPEC §11). */
class TradingRepository(private val api: ApiClient) {

    private val configState = MutableStateFlow<PublicConfig?>(null)
    val config: StateFlow<PublicConfig?> = configState.asStateFlow()

    suspend fun refreshConfig(): PublicConfig = api.get<PublicConfig>("v1/config/public").also { configState.value = it }

    suspend fun settings(): AgentSettings = api.get("v1/settings")

    suspend fun updateSettings(update: SettingsUpdate): AgentSettings = api.put("v1/settings", update)

    suspend fun switchExchange(exchangeId: String, closePositions: Boolean): AgentSettings =
        api.post("v1/settings/exchange", ExchangeSwitch(exchangeId, closePositions))

    suspend fun startAgent(): AgentSettings = api.post("v1/agent/start")

    suspend fun stopAgent(closePositions: Boolean): StopResult = api.post("v1/agent/stop", StopRequest(closePositions))

    suspend fun portfolio(): Portfolio = api.get("v1/portfolio")

    suspend fun history(days: Int): History = api.get("v1/portfolio/history") { parameter("days", days) }

    suspend fun resetPortfolio(startingCapital: Double): Portfolio =
        api.post("v1/portfolio/reset", ResetRequest(startingCapital))

    suspend fun trades(before: Long? = null): List<Trade> =
        api.get<Items<Trade>>("v1/trades") { parameter("before", before) }.items

    suspend fun decisions(before: Long? = null): List<Decision> =
        api.get<Items<Decision>>("v1/decisions") { parameter("before", before) }.items

    suspend fun assessments(): List<Assessment> = api.get<Items<Assessment>>("v1/assessments").items

    suspend fun news(before: Long? = null, all: Boolean = false): NewsPage =
        api.get("v1/news") {
            parameter("before", before)
            if (all) parameter("all", true)
        }

    suspend fun events(after: Long): EventsPage = api.get("v1/events") { parameter("after", after) }
}

/** LLM models: the user's own (`/v1/llm`) or, for the admin, the system ones (`/v1/admin/llm`). */
class LlmRepository(private val api: ApiClient) {
    private fun base(admin: Boolean) = if (admin) "v1/admin/llm/models" else "v1/llm/models"

    suspend fun models(admin: Boolean): List<LlmModel> = api.get<Items<LlmModel>>(base(admin)).items

    suspend fun create(admin: Boolean, model: LlmModelIn): LlmModel = api.post(base(admin), model)

    suspend fun update(admin: Boolean, id: Long, update: LlmModelUpdate): LlmModel = api.put("${base(admin)}/$id", update)

    suspend fun delete(admin: Boolean, id: Long) {
        api.delete<Ok>("${base(admin)}/$id")
    }

    suspend fun order(admin: Boolean, ids: List<Long>): List<LlmModel> =
        api.post<OrderRequest, Items<LlmModel>>("${base(admin)}/order", OrderRequest(ids)).items

    suspend fun status(): LlmStatus = api.get("v1/llm/status")
}

/** Admin screens (SPEC §11): users, usage, exchange fees, news sources, server config. */
class AdminRepository(private val api: ApiClient) {
    suspend fun overview(): AdminOverview = api.get("v1/admin/overview")

    suspend fun users(): List<AdminUser> = api.get<Items<AdminUser>>("v1/admin/users").items

    suspend fun updateUser(id: Long, update: AdminUserUpdate): List<AdminUser> =
        api.post<AdminUserUpdate, Items<AdminUser>>("v1/admin/users/$id", update).items

    suspend fun usage(days: Int): List<UsageRow> =
        api.get<Items<UsageRow>>("v1/admin/usage") { parameter("days", days) }.items

    suspend fun exchanges(): List<Exchange> = api.get<Items<Exchange>>("v1/admin/exchanges").items

    suspend fun updateExchange(id: String, update: ExchangeUpdate): List<Exchange> =
        api.put<ExchangeUpdate, Items<Exchange>>("v1/admin/exchanges/$id", update).items

    suspend fun sources(): List<NewsSource> = api.get<Items<NewsSource>>("v1/admin/sources").items

    suspend fun addSource(source: SourceIn): List<NewsSource> =
        api.post<SourceIn, Items<NewsSource>>("v1/admin/sources", source).items

    suspend fun updateSource(id: Long, update: SourceUpdate): List<NewsSource> =
        api.put<SourceUpdate, Items<NewsSource>>("v1/admin/sources/$id", update).items

    suspend fun deleteSource(id: Long): List<NewsSource> = api.delete<Items<NewsSource>>("v1/admin/sources/$id").items

    suspend fun config(): AdminConfig = api.get("v1/admin/config")

    suspend fun updateConfig(update: AdminConfigUpdate): AdminConfig = api.put("v1/admin/config", update)
}
