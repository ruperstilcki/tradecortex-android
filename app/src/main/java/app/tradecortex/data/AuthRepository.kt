package app.tradecortex.data

import android.app.Application
import android.content.Context
import androidx.credentials.ClearCredentialStateRequest
import androidx.credentials.CredentialManager
import androidx.credentials.GetCredentialRequest
import androidx.credentials.GetCredentialResponse
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.NoCredentialException
import app.tradecortex.notify.EventsWorker
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class SignInException(message: String) : Exception(message)

/**
 * Google sign-in (SPEC §5): Credential Manager gives a Google ID token, the server checks it and
 * returns its own session token.
 */
class AuthRepository(
    private val app: Application,
    private val api: ApiClient,
    private val settings: Settings,
    private val webClientId: String,
) {
    val signedIn: StateFlow<Boolean> = api.signedIn

    private val meState = MutableStateFlow<Me?>(null)
    val me: StateFlow<Me?> = meState.asStateFlow()

    val googleConfigured: Boolean get() = webClientId.isNotBlank()

    /** Shows Google's account picker; [activityContext] must be an Activity. False when the user closed it. */
    suspend fun signInWithGoogle(activityContext: Context): Boolean {
        if (!googleConfigured) throw SignInException("Google Web client ID is missing")
        val manager = CredentialManager.create(activityContext)
        val response: GetCredentialResponse = try {
            val option = GetGoogleIdOption.Builder()
                .setFilterByAuthorizedAccounts(false)
                .setServerClientId(webClientId)
                .build()
            manager.getCredential(activityContext, GetCredentialRequest.Builder().addCredentialOption(option).build())
        } catch (e: GetCredentialCancellationException) {
            return false
        } catch (e: NoCredentialException) {
            // No account offered in the bottom sheet: the full "Sign in with Google" flow.
            val option = GetSignInWithGoogleOption.Builder(webClientId).build()
            try {
                manager.getCredential(activityContext, GetCredentialRequest.Builder().addCredentialOption(option).build())
            } catch (e: GetCredentialCancellationException) {
                return false
            }
        }
        val idToken = GoogleIdTokenCredential.createFrom(response.credential.data).idToken
        val result: SignInResponse = api.post("v1/auth/google", SignInRequest(idToken))
        settings.lastEventId = 0
        meState.value = result.user
        api.setToken(result.token)
        EventsWorker.schedule(app)
        return true
    }

    suspend fun refreshMe(): Me = api.get<Me>("v1/me").also { meState.value = it }

    suspend fun acceptTerms(termsVersion: Int): Me =
        api.post<OnboardingRequest, Me>("v1/me/onboarding", OnboardingRequest(termsVersion, adult = true))
            .also { meState.value = it }

    suspend fun setUseSystemLlm(value: Boolean): Me =
        api.put<MeUpdate, Me>("v1/me", MeUpdate(useSystemLlm = value)).also { meState.value = it }

    /** Ends the session on the server (best effort) and on the phone. */
    suspend fun signOut(activityContext: Context?) {
        runCatching { api.post<Ok>("v1/auth/logout") }
        clearLocal(activityContext)
    }

    /** Deletes the account and all its data on the server (Play account deletion rule). */
    suspend fun deleteAccount(activityContext: Context?) {
        api.delete<Ok>("v1/me")
        clearLocal(activityContext)
    }

    private suspend fun clearLocal(activityContext: Context?) {
        EventsWorker.cancel(app)
        if (activityContext != null) {
            runCatching { CredentialManager.create(activityContext).clearCredentialState(ClearCredentialStateRequest()) }
        }
        meState.value = null
        api.setToken(null)
    }
}
