package app.tradecortex.ui.settings

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.data.AgentSettings
import app.tradecortex.data.ApiException
import app.tradecortex.data.LlmStatus
import app.tradecortex.data.SettingsUpdate
import app.tradecortex.ui.common.Load
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.toLoad
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

data class SettingsData(val settings: AgentSettings, val llm: LlmStatus?)

class SettingsViewModel(private val container: AppContainer) : ViewModel() {
    private val stateFlow = MutableStateFlow<Load<SettingsData>>(Load.Loading)
    val state: StateFlow<Load<SettingsData>> = stateFlow
    val busy = MutableStateFlow(false)

    /** Set when switching exchanges needs the open positions sold first. */
    val exchangeConflict = MutableStateFlow<String?>(null)

    fun load() {
        viewModelScope.launch {
            stateFlow.value = attempt {
                coroutineScope {
                    val llm = async { runCatching { container.llm.status() }.getOrNull() }
                    SettingsData(container.trading.settings(), llm.await())
                }
            }.toLoad()
        }
    }

    private fun current(): SettingsData? = (stateFlow.value as? Load.Ready)?.data

    private fun apply(settings: AgentSettings) {
        current()?.let { stateFlow.value = Load.Ready(it.copy(settings = settings)) }
    }

    fun update(update: SettingsUpdate, onError: (Throwable) -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { container.trading.updateSettings(update) }.onSuccess(::apply).onFailure(onError)
            busy.value = false
        }
    }

    /** Quietly keeps the server's language (for the agent's explanations) in step with the app's. */
    fun syncLanguage(language: String) {
        val s = current()?.settings ?: return
        if (s.language != language) update(SettingsUpdate(language = language)) {}
    }

    fun switchExchange(id: String, closePositions: Boolean, onError: (Throwable) -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { container.trading.switchExchange(id, closePositions) }
                .onSuccess {
                    exchangeConflict.value = null
                    apply(it)
                }
                .onFailure {
                    if (it is ApiException && it.code == "positions_open") exchangeConflict.value = id else onError(it)
                }
            busy.value = false
        }
    }

    fun resetPortfolio(capital: Double, onDone: () -> Unit, onError: (Throwable) -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { container.trading.resetPortfolio(capital) }.onSuccess { onDone() }.onFailure(onError)
            busy.value = false
        }
    }
}
