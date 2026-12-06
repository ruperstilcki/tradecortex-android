package app.tradecortex.ui.common

import androidx.annotation.StringRes
import app.tradecortex.R
import app.tradecortex.data.ApiException
import app.tradecortex.data.SignInException

/** Server codes → text in the app's language. Unknown codes fall back to a generic label. */
object Labels {

    @StringRes
    fun error(e: Throwable): Int = when (e) {
        is SignInException -> R.string.error_sign_in
        is ApiException -> when (e.code) {
            "network" -> R.string.error_network
            "not_configured" -> R.string.not_configured_title
            "unauthorized" -> R.string.error_session
            "blocked" -> R.string.blocked_title
            "not_approved" -> R.string.waiting_title
            "invalid_token" -> R.string.error_sign_in
            "positions_open" -> R.string.error_positions_open
            "exchange_error" -> R.string.error_exchange
            "terms_changed" -> R.string.error_terms_changed
            "validation" -> R.string.error_validation
            "forbidden" -> R.string.error_forbidden
            else -> if (e.status >= 500) R.string.error_server else R.string.error_generic
        }
        else -> R.string.error_generic
    }

    @StringRes
    fun agentStatus(status: String): Int = when (status) {
        "running" -> R.string.agent_running
        "paused_daily_loss" -> R.string.agent_paused
        "waiting_llm" -> R.string.agent_waiting_llm
        "stopped_drawdown" -> R.string.agent_stopped_drawdown
        else -> R.string.agent_stopped
    }

    @StringRes
    fun exitReason(reason: String?): Int = when (reason) {
        "take_profit" -> R.string.reason_take_profit
        "stop_loss" -> R.string.reason_stop_loss
        "trailing_stop" -> R.string.reason_trailing_stop
        "time_stop" -> R.string.reason_time_stop
        "signal" -> R.string.reason_signal
        "manual" -> R.string.reason_manual
        "entry", null -> R.string.reason_entry
        else -> R.string.reason_other
    }

    @StringRes
    fun decisionStatus(status: String): Int = when (status) {
        "executed" -> R.string.decision_executed
        "vetoed" -> R.string.decision_vetoed
        "skipped" -> R.string.decision_skipped
        "blocked" -> R.string.decision_blocked
        "failed" -> R.string.decision_failed
        else -> R.string.decision_pending
    }

    /** Why a decision did not go through, or null when there is nothing to explain. */
    @StringRes
    fun statusDetail(detail: String?, status: String): Int? = when (detail) {
        null -> null
        "llm_unavailable" -> if (status == "executed") R.string.detail_without_llm else R.string.detail_llm_unavailable
        "no_answer" -> R.string.detail_no_answer
        "daily_loss_pause" -> R.string.detail_daily_loss_pause
        "max_open_positions" -> R.string.detail_max_open_positions
        "max_exposure" -> R.string.detail_max_exposure
        "no_cash" -> R.string.detail_no_cash
        "below_min_notional", "below_min_amount" -> R.string.detail_below_min
        "insufficient_liquidity" -> R.string.detail_liquidity
        "exchange_error", "unknown_symbol" -> R.string.detail_exchange_error
        else -> R.string.detail_other
    }

    @StringRes
    fun plan(id: String): Int = when (id) {
        "day" -> R.string.plan_day
        "week" -> R.string.plan_week
        "month" -> R.string.plan_month
        "quarter" -> R.string.plan_quarter
        "half_year" -> R.string.plan_half_year
        else -> R.string.plan_week
    }

    @StringRes
    fun planDescription(id: String): Int = when (id) {
        "day" -> R.string.plan_day_desc
        "week" -> R.string.plan_week_desc
        "month" -> R.string.plan_month_desc
        "quarter" -> R.string.plan_quarter_desc
        "half_year" -> R.string.plan_half_year_desc
        else -> R.string.plan_week_desc
    }

    @StringRes
    fun riskProfile(id: String): Int = when (id) {
        "conservative" -> R.string.risk_conservative
        "moderate" -> R.string.risk_moderate
        "aggressive" -> R.string.risk_aggressive
        else -> R.string.risk_custom
    }

    @StringRes
    fun modelStatus(status: String): Int = when (status) {
        "available" -> R.string.model_available
        "cooldown" -> R.string.model_cooldown
        "exhausted" -> R.string.model_exhausted
        "invalid" -> R.string.model_invalid
        else -> R.string.model_off
    }

    @StringRes
    fun role(role: String?): Int = when (role) {
        "analysis" -> R.string.role_analysis
        "decision" -> R.string.role_decision
        else -> R.string.role_both
    }

    @StringRes
    fun feature(key: String): Int = when (key) {
        "news" -> R.string.feature_news
        "trend" -> R.string.feature_trend
        "htf_trend" -> R.string.feature_htf_trend
        "momentum" -> R.string.feature_momentum
        "volume" -> R.string.feature_volume
        "btc_trend" -> R.string.feature_btc_trend
        "fear_greed" -> R.string.feature_fear_greed
        else -> R.string.feature_other
    }

    @StringRes
    fun userStatus(status: String): Int = when (status) {
        "approved" -> R.string.user_approved
        "blocked" -> R.string.user_blocked
        else -> R.string.user_pending
    }
}
