package app.tradecortex

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import app.tradecortex.ui.navigation.AuthGate
import app.tradecortex.ui.theme.TradeCortexTheme

class MainActivity : ComponentActivity() {

    // Android 12 and older get the in-app language here; 13+ uses the per-app locale (AppLocale).
    override fun attachBaseContext(newBase: Context) {
        super.attachBaseContext(AppLocale.wrap(newBase))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        setContent { TradeCortexTheme { AuthGate() } }
    }
}
