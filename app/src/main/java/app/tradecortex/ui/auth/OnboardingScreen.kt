package app.tradecortex.ui.auth

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import app.tradecortex.BuildConfig
import app.tradecortex.R
import app.tradecortex.data.ApiException
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.errorText
import app.tradecortex.ui.common.openUrl
import kotlinx.coroutines.launch

/** Terms, privacy and 18+ before the first use (SPEC §5). */
@Composable
fun OnboardingScreen(termsVersion: Int, onSignOut: () -> Unit, onReload: () -> Unit) {
    val container = appContainer()
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var adult by rememberSaveable { mutableStateOf(false) }
    var terms by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    Surface(Modifier.fillMaxSize()) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(stringResource(R.string.onboarding_title), style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text(stringResource(R.string.onboarding_intro), style = MaterialTheme.typography.bodyLarge)
            Point(stringResource(R.string.onboarding_point_paper))
            Point(stringResource(R.string.onboarding_point_advice))
            Point(stringResource(R.string.onboarding_point_ai))
            Point(stringResource(R.string.onboarding_point_keys))
            Row {
                TextButton(onClick = { openUrl(context, "${BuildConfig.LEGAL_BASE_URL}/terms.html") }) {
                    Text(stringResource(R.string.legal_terms))
                }
                TextButton(onClick = { openUrl(context, "${BuildConfig.LEGAL_BASE_URL}/privacy.html") }) {
                    Text(stringResource(R.string.legal_privacy))
                }
            }
            CheckRow(adult, { adult = it }, stringResource(R.string.onboarding_adult))
            CheckRow(terms, { terms = it }, stringResource(R.string.onboarding_accept))
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            Spacer(Modifier.height(4.dp))
            Button(
                enabled = adult && terms && !busy,
                onClick = {
                    busy = true
                    error = null
                    scope.launch {
                        attempt { container.auth.acceptTerms(termsVersion) }.onFailure {
                            if (it is ApiException && it.code == "terms_changed") onReload() else error = errorText(context, it)
                        }
                        busy = false
                    }
                },
                modifier = Modifier.fillMaxWidth().height(52.dp),
            ) {
                if (busy) CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                else Text(stringResource(R.string.onboarding_continue))
            }
            TextButton(onClick = onSignOut, modifier = Modifier.align(Alignment.CenterHorizontally)) {
                Text(stringResource(R.string.action_sign_out))
            }
        }
    }
}

@Composable
private fun Point(text: String) {
    Row(verticalAlignment = Alignment.Top) {
        Icon(Icons.Outlined.Info, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(10.dp))
        Text(text, style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun CheckRow(checked: Boolean, onChange: (Boolean) -> Unit, text: String) {
    Row(
        Modifier.fillMaxWidth().clickable { onChange(!checked) }.padding(vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Checkbox(checked = checked, onCheckedChange = onChange)
        Text(text, style = MaterialTheme.typography.bodyMedium)
    }
}
