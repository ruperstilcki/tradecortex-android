package app.tradecortex.ui.navigation

import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ShowChart
import androidx.compose.material.icons.outlined.Newspaper
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.platform.LocalContext
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.navigation.NavGraph.Companion.findStartDestination
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import app.tradecortex.R
import app.tradecortex.data.Me
import app.tradecortex.notify.Notifications
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.admin.AdminScreen
import app.tradecortex.ui.decisions.DecisionsScreen
import app.tradecortex.ui.news.NewsScreen
import app.tradecortex.ui.overview.OverviewScreen
import app.tradecortex.ui.settings.LlmModelsScreen
import app.tradecortex.ui.settings.SettingsScreen

/** Trade notifications need the Android 13+ permission; ask once, the switches in Settings can ask again. */
@Composable
private fun AskForNotificationsOnce() {
    val context = LocalContext.current
    val settings = appContainer().settings
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
    LaunchedEffect(Unit) {
        if (Build.VERSION.SDK_INT >= 33 && !settings.notificationsAsked && !Notifications.canPost(context)) {
            settings.notificationsAsked = true
            launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
}

object Routes {
    const val OVERVIEW = "overview"
    const val DECISIONS = "decisions"
    const val NEWS = "news"
    const val SETTINGS = "settings"
    const val LLM = "llm"
    const val ADMIN = "admin"
}

private data class Tab(val route: String, @StringRes val label: Int, val icon: ImageVector)

private val tabs = listOf(
    Tab(Routes.OVERVIEW, R.string.tab_overview, Icons.AutoMirrored.Outlined.ShowChart),
    Tab(Routes.DECISIONS, R.string.tab_decisions, Icons.Outlined.Psychology),
    Tab(Routes.NEWS, R.string.tab_news, Icons.Outlined.Newspaper),
    Tab(Routes.SETTINGS, R.string.tab_settings, Icons.Outlined.Settings),
)

/** The app proper: bottom navigation with Overview, Decisions, News and Settings (SPEC §13). */
@Composable
fun MainScreen(me: Me) {
    val nav = rememberNavController()
    AskForNotificationsOnce()
    val entry by nav.currentBackStackEntryAsState()
    val route = entry?.destination?.route
    val showBar = tabs.any { it.route == route }

    Scaffold(
        bottomBar = {
            if (showBar) {
                NavigationBar {
                    tabs.forEach { tab ->
                        NavigationBarItem(
                            selected = route == tab.route,
                            onClick = {
                                nav.navigate(tab.route) {
                                    popUpTo(nav.graph.findStartDestination().id) { saveState = true }
                                    launchSingleTop = true
                                    restoreState = true
                                }
                            },
                            icon = { Icon(tab.icon, contentDescription = null) },
                            label = { Text(stringResource(tab.label)) },
                        )
                    }
                }
            }
        },
    ) { padding ->
        NavHost(nav, startDestination = Routes.OVERVIEW, modifier = Modifier.padding(bottom = padding.calculateBottomPadding())) {
            composable(Routes.OVERVIEW) { OverviewScreen(onOpenLlm = { nav.navigate(Routes.LLM) }) }
            composable(Routes.DECISIONS) { DecisionsScreen() }
            composable(Routes.NEWS) { NewsScreen() }
            composable(Routes.SETTINGS) {
                SettingsScreen(
                    me = me,
                    onOpenLlm = { nav.navigate(Routes.LLM) },
                    onOpenAdmin = { nav.navigate(Routes.ADMIN) },
                )
            }
            composable(Routes.LLM) { LlmModelsScreen(onBack = { nav.popBackStack() }) }
            composable(Routes.ADMIN) { AdminScreen(onBack = { nav.popBackStack() }) }
        }
    }
}
