package app.tradecortex.ui.navigation

import androidx.activity.compose.LocalActivity
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Block
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.HourglassTop
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.res.stringResource
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.BuildConfig
import app.tradecortex.R
import app.tradecortex.data.ApiException
import app.tradecortex.ui.auth.OnboardingScreen
import app.tradecortex.ui.auth.SignInScreen
import app.tradecortex.ui.common.ErrorBox
import app.tradecortex.ui.common.InfoScreen
import app.tradecortex.ui.common.Labels
import app.tradecortex.ui.common.LoadingBox
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.common.appViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

/**
 * What the user sees before the app proper (SPEC §13): not configured, sign-in, blocked, update
 * required, waiting list, onboarding (terms, 18+), or the app. Kept outside the NavHost so these
 * screens never sit in the back stack.
 */
@Composable
fun AuthGate() {
    if (BuildConfig.API_BASE_URL.isBlank()) {
        InfoScreen(Icons.Filled.CloudOff, stringResource(R.string.not_configured_title), stringResource(R.string.not_configured_text))
        return
    }
    val container = appContainer()
    val signedIn by container.auth.signedIn.collectAsStateWithLifecycle()
    if (signedIn) SignedIn() else SignInScreen()
}

sealed interface Gate {
    data object Loading : Gate
    data class Error(val messageRes: Int) : Gate
    data object Blocked : Gate
    data object Ready : Gate
}

class GateViewModel(private val container: AppContainer) : ViewModel() {
    private val stateFlow = MutableStateFlow<Gate>(Gate.Loading)
    val state: StateFlow<Gate> = stateFlow
    private var loadedFor: String? = null

    /** Loads once per session token (a new sign-in loads again). */
    fun loadFor(token: String?) {
        if (token == loadedFor && stateFlow.value != Gate.Loading) return
        loadedFor = token
        reload()
    }

    fun reload() {
        viewModelScope.launch {
            stateFlow.value = Gate.Loading
            stateFlow.value = try {
                coroutineScope {
                    val config = async { container.trading.refreshConfig() }
                    container.auth.refreshMe()
                    config.await()
                }
                Gate.Ready
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiException) {
                if (e.code == "blocked") Gate.Blocked else Gate.Error(Labels.error(e))
            } catch (e: Exception) {
                Gate.Error(Labels.error(e))
            }
        }
    }
}

@Composable
private fun SignedIn() {
    val container = appContainer()
    val vm = appViewModel { c, _ -> GateViewModel(c) }
    LaunchedEffect(Unit) { vm.loadFor(container.api.token) }
    val state by vm.state.collectAsStateWithLifecycle()
    val me by container.auth.me.collectAsStateWithLifecycle()
    val config by container.trading.config.collectAsStateWithLifecycle()
    val scope = rememberCoroutineScope()
    val activity = LocalActivity.current
    val signOut: () -> Unit = { scope.launch { container.auth.signOut(activity) } }

    when (val s = state) {
        Gate.Loading -> LoadingBox()
        is Gate.Error -> ErrorBox(s.messageRes, onRetry = vm::reload)
        Gate.Blocked -> InfoScreen(
            Icons.Filled.Block,
            stringResource(R.string.blocked_title),
            stringResource(R.string.blocked_text),
            action = stringResource(R.string.action_sign_out),
            onAction = signOut,
        )
        Gate.Ready -> {
            val user = me ?: return LoadingBox()
            val cfg = config ?: return LoadingBox()
            when {
                cfg.minAppVersion > BuildConfig.VERSION_CODE -> InfoScreen(
                    Icons.Filled.SystemUpdate,
                    stringResource(R.string.update_title),
                    stringResource(R.string.update_text),
                )
                user.status == "pending" -> InfoScreen(
                    Icons.Filled.HourglassTop,
                    stringResource(R.string.waiting_title),
                    stringResource(R.string.waiting_text, user.email),
                    action = stringResource(R.string.waiting_check),
                    onAction = vm::reload,
                    secondary = stringResource(R.string.action_sign_out),
                    onSecondary = signOut,
                )
                !user.termsAccepted -> OnboardingScreen(termsVersion = cfg.termsVersion, onSignOut = signOut, onReload = vm::reload)
                else -> MainScreen(user)
            }
        }
    }
}
