package app.tradecortex.data

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

// Shapes of the server API (SPEC §11). Field names follow the JSON (camelCase).

@Serializable
data class Items<T>(val items: List<T> = emptyList())

@Serializable
data class Ok(val ok: Boolean = true)

// -- account --------------------------------------------------------------------------------------

@Serializable
data class Me(
    val id: Long,
    val email: String,
    val name: String = "",
    val role: String = "user",
    val status: String = "pending",
    val termsVersion: Int = 1,
    val termsAccepted: Boolean = false,
    val useSystemLlm: Boolean = true,
) {
    val isAdmin: Boolean get() = role == "admin"
}

@Serializable
data class SignInRequest(val idToken: String)

@Serializable
data class SignInResponse(val token: String, val user: Me)

@Serializable
data class OnboardingRequest(val termsVersion: Int, val adult: Boolean)

@Serializable
data class MeUpdate(val useSystemLlm: Boolean? = null)

@Serializable
data class PlanInfo(val id: String, val cadenceMs: Long, val timeframe: String, val timeStopMs: Long)

@Serializable
data class RiskLimits(
    val riskPerTrade: Double,
    val maxPosition: Double,
    val maxOpenPositions: Int,
    val minEdge: Double,
    val dailyLossLimit: Double,
    val maxDrawdown: Double,
    val maxExposure: Double,
)

@Serializable
data class Exchange(
    val id: String,
    val name: String,
    val makerFee: Double,
    val takerFee: Double,
    val discountName: String? = null,
    val discountRate: Double? = null,
    val quote: String,
    val enabled: Boolean = true,
)

@Serializable
data class PublicConfig(
    val termsVersion: Int = 1,
    val minAppVersion: Int = 1,
    val assetUniverse: List<String> = emptyList(),
    val plans: List<PlanInfo> = emptyList(),
    val riskProfiles: Map<String, RiskLimits> = emptyMap(),
    val exchanges: List<Exchange> = emptyList(),
)

// -- agent settings -------------------------------------------------------------------------------

@Serializable
data class AgentState(
    val enabled: Boolean,
    /** stopped | stopped_drawdown | paused_daily_loss | waiting_llm | running */
    val status: String,
    val stopReason: String? = null,
    val pausedUntil: Long? = null,
    val llmUnavailableUntil: Long? = null,
    val nextRunAt: Long? = null,
    val lastRunAt: Long? = null,
)

@Serializable
data class AgentSettings(
    val exchangeId: String,
    val plan: String,
    val riskProfile: String,
    val risk: RiskLimits,
    val symbols: List<String>,
    val language: String? = null,
    val bnbDiscount: Boolean = false,
    val trailingStop: Boolean = true,
    val entryRequiresNews: Boolean = true,
    val allowEntriesWithoutLlm: Boolean = false,
    val agent: AgentState,
)

@Serializable
data class RiskUpdate(
    val riskPerTrade: Double? = null,
    val maxPosition: Double? = null,
    val maxOpenPositions: Int? = null,
    val minEdge: Double? = null,
    val dailyLossLimit: Double? = null,
    val maxDrawdown: Double? = null,
    val maxExposure: Double? = null,
)

@Serializable
data class SettingsUpdate(
    val plan: String? = null,
    val riskProfile: String? = null,
    val risk: RiskUpdate? = null,
    val symbols: List<String>? = null,
    val language: String? = null,
    val bnbDiscount: Boolean? = null,
    val trailingStop: Boolean? = null,
    val entryRequiresNews: Boolean? = null,
    val allowEntriesWithoutLlm: Boolean? = null,
)

@Serializable
data class ExchangeSwitch(val exchangeId: String, val closePositions: Boolean = false)

@Serializable
data class StopRequest(val closePositions: Boolean = false)

@Serializable
data class StopResult(val settings: AgentSettings, val closed: Int = 0, val failed: Int = 0)

// -- portfolio ------------------------------------------------------------------------------------

@Serializable
data class Position(
    val id: Long,
    val asset: String,
    val symbol: String,
    val qty: Double,
    val entryPrice: Double,
    val price: Double,
    val value: Double,
    val cost: Double,
    val pnl: Double,
    val pnlPct: Double,
    val stopLoss: Double,
    val takeProfit: Double,
    val plan: String,
    val openedAt: Long,
    val timeStopAt: Long,
    val stale: Boolean = false,
)

@Serializable
data class Portfolio(
    val id: Long,
    val exchangeId: String,
    val quote: String,
    val startingCapital: Double,
    val cash: Double,
    val exposure: Double,
    val equity: Double,
    val pnl: Double,
    val pnlPct: Double,
    val benchmark: Double? = null,
    val benchmarkPnlPct: Double? = null,
    val createdAt: Long,
    val agentStatus: String,
    val positions: List<Position> = emptyList(),
)

@Serializable
data class HistoryPoint(val ts: Long, val equity: Double, val benchmark: Double? = null)

@Serializable
data class History(val startingCapital: Double, val points: List<HistoryPoint> = emptyList())

@Serializable
data class ResetRequest(val startingCapital: Double)

@Serializable
data class Trade(
    val id: Long,
    val symbol: String,
    val side: String,
    val qty: Double,
    val price: Double,
    val notional: Double,
    val fee: Double,
    val reason: String,
    val pnl: Double? = null,
    val createdAt: Long,
)

@Serializable
data class NewsRef(
    val id: Long,
    val title: String,
    val url: String? = null,
    val source: String? = null,
    val publishedAt: Long? = null,
)

@Serializable
data class Decision(
    val id: Long,
    val symbol: String,
    val action: String,
    /** pending | executed | vetoed | skipped | blocked | failed */
    val status: String,
    val statusDetail: String? = null,
    val p: Double? = null,
    val pBreakeven: Double? = null,
    val ev: Double? = null,
    val slPct: Double? = null,
    val tpPct: Double? = null,
    val notional: Double? = null,
    val features: JsonObject = JsonObject(emptyMap()),
    val news: List<NewsRef> = emptyList(),
    val llmModel: String? = null,
    val llmReason: String? = null,
    val outcome: String? = null,
    val outcomePnl: Double? = null,
    val createdAt: Long,
)

@Serializable
data class Assessment(
    val asset: String,
    val symbol: String,
    val price: Double? = null,
    val p: Double? = null,
    val pBreakeven: Double? = null,
    val ev: Double? = null,
    val news: Double? = null,
    val features: JsonObject = JsonObject(emptyMap()),
    val updatedAt: Long? = null,
)

// -- news -----------------------------------------------------------------------------------------

@Serializable
data class Signal(val asset: String, val direction: Int, val impact: Int, val confidence: Double)

@Serializable
data class NewsItem(
    val id: Long,
    val source: String,
    val title: String,
    val url: String? = null,
    val publishedAt: Long? = null,
    val status: String,
    val relevant: Boolean? = null,
    val category: String? = null,
    val novelty: String? = null,
    val summary: String? = null,
    val duplicates: Int = 0,
    val signals: List<Signal> = emptyList(),
)

@Serializable
data class FearGreed(val value: Double, val label: String? = null, val updatedAt: Long? = null)

@Serializable
data class NewsPage(val items: List<NewsItem> = emptyList(), val fearGreed: FearGreed? = null)

@Serializable
data class Event(val id: Long, val kind: String, val data: JsonObject = JsonObject(emptyMap()), val createdAt: Long)

@Serializable
data class EventsPage(val items: List<Event> = emptyList(), val latestId: Long = 0)

// -- LLM models -----------------------------------------------------------------------------------

@Serializable
data class LlmModel(
    val id: Long,
    /** gemini | openai */
    val provider: String,
    val baseUrl: String? = null,
    val model: String,
    val label: String? = null,
    val keyHint: String = "",
    /** analysis | decision | both (system models only) */
    val role: String? = null,
    val priority: Int = 0,
    val enabled: Boolean = true,
    /** available | cooldown | exhausted | invalid | off */
    val status: String = "available",
    val availableAt: Long? = null,
    val exhaustedReason: String? = null,
    val invalidReason: String? = null,
    val lastError: String? = null,
    val lastUsedAt: Long? = null,
    val callsToday: Int = 0,
    val errorsToday: Int = 0,
) {
    val display: String get() = label?.takeIf { it.isNotBlank() } ?: model
}

@Serializable
data class LlmModelIn(
    val provider: String,
    val model: String,
    val apiKey: String,
    val baseUrl: String? = null,
    val label: String = "",
    val role: String? = null,
    val enabled: Boolean = true,
)

@Serializable
data class LlmModelUpdate(
    val model: String? = null,
    val apiKey: String? = null,
    val baseUrl: String? = null,
    val label: String? = null,
    val role: String? = null,
    val enabled: Boolean? = null,
)

@Serializable
data class OrderRequest(val ids: List<Long>)

@Serializable
data class LlmStatus(
    val activeModel: String? = null,
    val ownModels: Int = 0,
    val ownAvailable: Int = 0,
    val useSystemLlm: Boolean = true,
    val systemAvailable: Boolean = false,
    val systemDecisionsUsed: Int = 0,
    val systemDecisionLimit: Int = 0,
)

// -- admin ----------------------------------------------------------------------------------------

@Serializable
data class AdminOverview(
    val usersPending: Int = 0,
    val usersApproved: Int = 0,
    val agentsRunning: Int = 0,
    val newsPending: Int = 0,
    val newsToday: Int = 0,
    val systemModels: Int = 0,
    val systemModelsAvailable: Int = 0,
)

@Serializable
data class AdminUser(
    val id: Long,
    val email: String,
    val name: String = "",
    val role: String,
    val status: String,
    val createdAt: Long,
    val lastSeenAt: Long? = null,
    val agentEnabled: Boolean = false,
    val llmDailyLimit: Int? = null,
    val effectiveLimit: Int = 0,
    val systemCallsToday: Int = 0,
)

@Serializable
data class AdminUserUpdate(
    val status: String? = null,
    val role: String? = null,
    val llmDailyLimit: Int? = null,
    val resetLlmDailyLimit: Boolean = false,
)

@Serializable
data class UsageRow(
    val day: String,
    val role: String,
    val system: Boolean,
    val model: String,
    val user: String? = null,
    val calls: Int,
    val errors: Int,
    val inputTokens: Long = 0,
    val outputTokens: Long = 0,
)

@Serializable
data class ExchangeUpdate(
    val makerFee: Double? = null,
    val takerFee: Double? = null,
    val discountRate: Double? = null,
    val enabled: Boolean? = null,
)

@Serializable
data class NewsSource(
    val id: Long,
    val kind: String,
    val name: String,
    val url: String,
    val enabled: Boolean,
    val intervalS: Int,
    val lastFetchedAt: Long? = null,
    val lastError: String? = null,
)

@Serializable
data class SourceIn(val name: String, val url: String, val intervalS: Int = 300)

@Serializable
data class SourceUpdate(
    val name: String? = null,
    val url: String? = null,
    val intervalS: Int? = null,
    val enabled: Boolean? = null,
)

@Serializable
data class AdminConfig(
    val autoApprove: Boolean = false,
    val systemDecisionsPerUserDay: Int = 48,
    val assetUniverse: List<String> = emptyList(),
    val defaultSymbols: List<String> = emptyList(),
    val defaultStartingCapital: Double = 10_000.0,
    val termsVersion: Int = 1,
    val minAppVersion: Int = 1,
)

@Serializable
data class AdminConfigUpdate(
    val autoApprove: Boolean? = null,
    val systemDecisionsPerUserDay: Int? = null,
    val assetUniverse: List<String>? = null,
    val defaultSymbols: List<String>? = null,
    val defaultStartingCapital: Double? = null,
    val termsVersion: Int? = null,
    val minAppVersion: Int? = null,
)
