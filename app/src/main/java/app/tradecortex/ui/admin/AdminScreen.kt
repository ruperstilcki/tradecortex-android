package app.tradecortex.ui.admin

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.PrimaryScrollableTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.R
import app.tradecortex.data.AdminConfig
import app.tradecortex.data.AdminConfigUpdate
import app.tradecortex.data.AdminOverview
import app.tradecortex.data.AdminUser
import app.tradecortex.data.AdminUserUpdate
import app.tradecortex.data.Exchange
import app.tradecortex.data.ExchangeUpdate
import app.tradecortex.data.NewsSource
import app.tradecortex.data.SourceIn
import app.tradecortex.data.SourceUpdate
import app.tradecortex.data.UsageRow
import app.tradecortex.ui.common.ConfirmDialog
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Labels
import app.tradecortex.ui.common.Load
import app.tradecortex.ui.common.LoadContent
import app.tradecortex.ui.common.Pill
import app.tradecortex.ui.common.Screen
import app.tradecortex.ui.common.SectionCard
import app.tradecortex.ui.common.ValueRow
import app.tradecortex.ui.common.appViewModel
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.errorText
import app.tradecortex.ui.common.toLoad
import app.tradecortex.ui.common.toast
import app.tradecortex.ui.settings.LlmModelsContent
import app.tradecortex.ui.settings.NumberField
import app.tradecortex.ui.settings.SwitchRow
import app.tradecortex.ui.theme.PnlColors
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class AdminViewModel(private val container: AppContainer) : ViewModel() {
    val overview = MutableStateFlow<Load<AdminOverview>>(Load.Loading)
    val users = MutableStateFlow<Load<List<AdminUser>>>(Load.Loading)
    val usage = MutableStateFlow<Load<List<UsageRow>>>(Load.Loading)
    val usageDays = MutableStateFlow(7)
    val exchanges = MutableStateFlow<Load<List<Exchange>>>(Load.Loading)
    val sources = MutableStateFlow<Load<List<NewsSource>>>(Load.Loading)
    val config = MutableStateFlow<Load<AdminConfig>>(Load.Loading)
    val busy = MutableStateFlow(false)

    fun load(tab: Int) {
        viewModelScope.launch {
            val a = container.admin
            when (tab) {
                0 -> overview.value = attempt { a.overview() }.toLoad()
                1 -> users.value = attempt { a.users() }.toLoad()
                3 -> usage.value = attempt { a.usage(usageDays.value) }.toLoad()
                4 -> exchanges.value = attempt { a.exchanges() }.toLoad()
                5 -> sources.value = attempt { a.sources() }.toLoad()
                6 -> config.value = attempt { a.config() }.toLoad()
            }
        }
    }

    private fun <T> act(target: MutableStateFlow<Load<T>>, onError: (Throwable) -> Unit, block: suspend () -> T) {
        viewModelScope.launch {
            busy.value = true
            attempt { block() }.onSuccess { target.value = Load.Ready(it) }.onFailure(onError)
            busy.value = false
        }
    }

    fun setUsageDays(days: Int) {
        usageDays.value = days
        load(3)
    }

    fun updateUser(id: Long, update: AdminUserUpdate, onError: (Throwable) -> Unit) =
        act(users, onError) { container.admin.updateUser(id, update) }

    fun updateExchange(id: String, update: ExchangeUpdate, onError: (Throwable) -> Unit) =
        act(exchanges, onError) { container.admin.updateExchange(id, update) }

    fun addSource(source: SourceIn, onError: (Throwable) -> Unit) = act(sources, onError) { container.admin.addSource(source) }

    fun updateSource(id: Long, update: SourceUpdate, onError: (Throwable) -> Unit) =
        act(sources, onError) { container.admin.updateSource(id, update) }

    fun deleteSource(id: Long, onError: (Throwable) -> Unit) = act(sources, onError) { container.admin.deleteSource(id) }

    fun saveConfig(update: AdminConfigUpdate, onDone: () -> Unit, onError: (Throwable) -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { container.admin.updateConfig(update) }
                .onSuccess {
                    config.value = Load.Ready(it)
                    onDone()
                }
                .onFailure(onError)
            busy.value = false
        }
    }
}

private val tabs = listOf(
    R.string.admin_tab_overview, R.string.admin_tab_users, R.string.admin_tab_models, R.string.admin_tab_usage,
    R.string.admin_tab_exchanges, R.string.admin_tab_sources, R.string.admin_tab_config,
)

/** Admin tools (SPEC §11, §13): waiting list, system models, usage, fees, news sources, config. */
@Composable
fun AdminScreen(onBack: () -> Unit) {
    val vm = appViewModel { c, _ -> AdminViewModel(c) }
    var tab by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(tab) { vm.load(tab) }
    Screen(title = stringResource(R.string.admin_title), onBack = onBack) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            PrimaryScrollableTabRow(selectedTabIndex = tab, edgePadding = 8.dp) {
                tabs.forEachIndexed { i, res -> Tab(selected = tab == i, onClick = { tab = i }, text = { Text(stringResource(res)) }) }
            }
            when (tab) {
                0 -> OverviewTab(vm)
                1 -> UsersTab(vm)
                2 -> LlmModelsContent(admin = true)
                3 -> UsageTab(vm)
                4 -> ExchangesTab(vm)
                5 -> SourcesTab(vm)
                else -> ConfigTab(vm)
            }
        }
    }
}

@Composable
private fun OverviewTab(vm: AdminViewModel) {
    val state by vm.overview.collectAsStateWithLifecycle()
    LoadContent(state, onRetry = { vm.load(0) }) { o ->
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp)) {
            SectionCard {
                ValueRow(stringResource(R.string.admin_users_pending), o.usersPending.toString(),
                    valueColor = if (o.usersPending > 0) MaterialTheme.colorScheme.tertiary else androidx.compose.ui.graphics.Color.Unspecified)
                ValueRow(stringResource(R.string.admin_users_approved), o.usersApproved.toString())
                ValueRow(stringResource(R.string.admin_agents_running), o.agentsRunning.toString())
                ValueRow(stringResource(R.string.admin_news_today), o.newsToday.toString())
                ValueRow(stringResource(R.string.admin_news_pending), o.newsPending.toString())
                ValueRow(stringResource(R.string.admin_system_models), "${o.systemModelsAvailable} / ${o.systemModels}",
                    valueColor = if (o.systemModelsAvailable == 0) PnlColors.loss else androidx.compose.ui.graphics.Color.Unspecified)
            }
            if (o.systemModels == 0) {
                Spacer(Modifier.height(12.dp))
                Text(stringResource(R.string.admin_no_models_hint), color = MaterialTheme.colorScheme.error)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun UsersTab(vm: AdminViewModel) {
    val context = LocalContext.current
    val state by vm.users.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    var limitFor by remember { mutableStateOf<AdminUser?>(null) }
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }
    LoadContent(state, onRetry = { vm.load(1) }) { users ->
        LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            items(users, key = { it.id }) { u ->
                SectionCard {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(u.email, fontWeight = FontWeight.SemiBold)
                            if (u.name.isNotBlank()) Text(u.name, style = MaterialTheme.typography.bodySmall)
                        }
                        Pill(
                            stringResource(Labels.userStatus(u.status)),
                            when (u.status) {
                                "approved" -> PnlColors.profit
                                "blocked" -> PnlColors.loss
                                else -> MaterialTheme.colorScheme.tertiary
                            },
                        )
                    }
                    Text(
                        stringResource(
                            R.string.admin_user_meta,
                            Format.dateTime(u.createdAt),
                            u.lastSeenAt?.let { Format.relative(it) } ?: "—",
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    ValueRow(stringResource(R.string.admin_user_role), if (u.role == "admin") "admin" else "user")
                    ValueRow(stringResource(R.string.admin_user_agent), stringResource(if (u.agentEnabled) R.string.agent_running else R.string.agent_stopped))
                    ValueRow(
                        stringResource(R.string.admin_user_llm),
                        "${u.systemCallsToday} / ${u.effectiveLimit}" + if (u.llmDailyLimit == null) " (${stringResource(R.string.admin_default)})" else "",
                    )
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        if (u.status != "approved") {
                            TextButton(enabled = !busy, onClick = { vm.updateUser(u.id, AdminUserUpdate(status = "approved"), onError) }) {
                                Text(stringResource(R.string.admin_approve))
                            }
                        }
                        if (u.status != "blocked") {
                            TextButton(enabled = !busy, onClick = { vm.updateUser(u.id, AdminUserUpdate(status = "blocked"), onError) }) {
                                Text(stringResource(R.string.admin_block), color = MaterialTheme.colorScheme.error)
                            }
                        }
                        TextButton(enabled = !busy, onClick = { limitFor = u }) { Text(stringResource(R.string.admin_limit)) }
                        TextButton(enabled = !busy, onClick = {
                            vm.updateUser(u.id, AdminUserUpdate(role = if (u.role == "admin") "user" else "admin"), onError)
                        }) { Text(stringResource(if (u.role == "admin") R.string.admin_remove_admin else R.string.admin_make_admin)) }
                    }
                }
            }
        }
    }
    limitFor?.let { u ->
        var text by remember { mutableStateOf(u.llmDailyLimit?.toString() ?: "") }
        AlertDialog(
            onDismissRequest = { limitFor = null },
            title = { Text(stringResource(R.string.admin_limit)) },
            text = {
                Column {
                    Text(stringResource(R.string.admin_limit_text, u.email))
                    NumberField(stringResource(R.string.admin_limit_field), text, "0 – 10 000", decimal = false) { text = it }
                }
            },
            confirmButton = {
                TextButton(enabled = text.toIntOrNull() != null, onClick = {
                    limitFor = null
                    vm.updateUser(u.id, AdminUserUpdate(llmDailyLimit = text.toInt()), onError)
                }) { Text(stringResource(R.string.action_save)) }
            },
            dismissButton = {
                TextButton(onClick = {
                    limitFor = null
                    vm.updateUser(u.id, AdminUserUpdate(resetLlmDailyLimit = true), onError)
                }) { Text(stringResource(R.string.admin_limit_default)) }
            },
        )
    }
}

@Composable
private fun UsageTab(vm: AdminViewModel) {
    val state by vm.usage.collectAsStateWithLifecycle()
    val days by vm.usageDays.collectAsStateWithLifecycle()
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(1, 7, 30).forEach { d ->
                FilterChip(selected = days == d, onClick = { vm.setUsageDays(d) }, label = { Text(stringResource(R.string.days_short, d)) })
            }
        }
        LoadContent(state, onRetry = { vm.load(3) }) { rows ->
            LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (rows.isEmpty()) item { Text(stringResource(R.string.admin_usage_empty)) }
                items(rows) { r ->
                    SectionCard {
                        Text("${r.day} · ${r.model}", fontWeight = FontWeight.SemiBold)
                        Text(
                            listOfNotNull(
                                stringResource(Labels.role(r.role)),
                                stringResource(if (r.system) R.string.admin_usage_system else R.string.admin_usage_own),
                                r.user,
                            ).joinToString(" · "),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        ValueRow(stringResource(R.string.admin_usage_calls), "${r.calls} (${r.errors} ${stringResource(R.string.admin_usage_errors)})")
                        ValueRow(stringResource(R.string.admin_usage_tokens), "${r.inputTokens} / ${r.outputTokens}")
                    }
                }
            }
        }
    }
}

@Composable
private fun ExchangesTab(vm: AdminViewModel) {
    val context = LocalContext.current
    val state by vm.exchanges.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    var editing by remember { mutableStateOf<Exchange?>(null) }
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }
    LoadContent(state, onRetry = { vm.load(4) }) { list ->
        LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item { Text(stringResource(R.string.admin_fees_note), style = MaterialTheme.typography.bodySmall) }
            items(list, key = { it.id }) { e ->
                SectionCard(title = e.name) {
                    ValueRow(stringResource(R.string.fee_maker), Format.pct(e.makerFee, decimals = 3))
                    ValueRow(stringResource(R.string.fee_taker_label), Format.pct(e.takerFee, decimals = 3))
                    e.discountName?.let { ValueRow(it, Format.pct(e.discountRate ?: 0.0, decimals = 0)) }
                    ValueRow(stringResource(R.string.admin_quote), e.quote)
                    SwitchRow(stringResource(R.string.admin_enabled), null, e.enabled, !busy) {
                        vm.updateExchange(e.id, ExchangeUpdate(enabled = it), onError)
                    }
                    TextButton(onClick = { editing = e }, enabled = !busy) { Text(stringResource(R.string.admin_edit_fees)) }
                }
            }
        }
    }
    editing?.let { e ->
        var maker by remember { mutableStateOf((e.makerFee * 100).toString()) }
        var taker by remember { mutableStateOf((e.takerFee * 100).toString()) }
        var discount by remember { mutableStateOf(((e.discountRate ?: 0.0) * 100).toString()) }
        fun pct(s: String) = s.replace(',', '.').trim().toDoubleOrNull()?.div(100)
        AlertDialog(
            onDismissRequest = { editing = null },
            title = { Text(e.name) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    NumberField(stringResource(R.string.fee_maker), maker, "%") { maker = it }
                    NumberField(stringResource(R.string.fee_taker_label), taker, "%") { taker = it }
                    if (e.discountName != null) NumberField(e.discountName, discount, "%") { discount = it }
                }
            },
            confirmButton = {
                TextButton(enabled = pct(maker) != null && pct(taker) != null, onClick = {
                    editing = null
                    vm.updateExchange(
                        e.id,
                        ExchangeUpdate(makerFee = pct(maker), takerFee = pct(taker), discountRate = if (e.discountName != null) pct(discount) else null),
                        onError,
                    )
                }) { Text(stringResource(R.string.action_save)) }
            },
            dismissButton = { TextButton(onClick = { editing = null }) { Text(stringResource(R.string.action_cancel)) } },
        )
    }
}

@Composable
private fun SourcesTab(vm: AdminViewModel) {
    val context = LocalContext.current
    val state by vm.sources.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    var adding by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf<NewsSource?>(null) }
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }
    LoadContent(state, onRetry = { vm.load(5) }) { list ->
        LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            item { Button(onClick = { adding = true }, enabled = !busy) { Text(stringResource(R.string.admin_add_source)) } }
            items(list, key = { it.id }) { s ->
                SectionCard {
                    SwitchRow(s.name, s.url, s.enabled, !busy) { vm.updateSource(s.id, SourceUpdate(enabled = it), onError) }
                    Text(
                        stringResource(
                            R.string.admin_source_meta,
                            s.kind,
                            s.intervalS / 60,
                            s.lastFetchedAt?.let { Format.relative(it) } ?: "—",
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    s.lastError?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
                    if (s.kind == "rss") {
                        TextButton(onClick = { deleting = s }, enabled = !busy) {
                            Text(stringResource(R.string.action_delete), color = MaterialTheme.colorScheme.error)
                        }
                    }
                }
            }
        }
    }
    if (adding) {
        var name by remember { mutableStateOf("") }
        var url by remember { mutableStateOf("https://") }
        var minutes by remember { mutableStateOf("5") }
        val valid = name.isNotBlank() && url.startsWith("https://") && url.length > 10 && (minutes.toIntOrNull() ?: 0) in 1..1440
        AlertDialog(
            onDismissRequest = { adding = false },
            title = { Text(stringResource(R.string.admin_add_source)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(name, { name = it }, label = { Text(stringResource(R.string.admin_source_name)) }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    OutlinedTextField(url, { url = it }, label = { Text(stringResource(R.string.admin_source_url)) }, singleLine = true, modifier = Modifier.fillMaxWidth())
                    NumberField(stringResource(R.string.admin_source_interval), minutes, null, decimal = false) { minutes = it }
                }
            },
            confirmButton = {
                TextButton(enabled = valid, onClick = {
                    adding = false
                    vm.addSource(SourceIn(name.trim(), url.trim(), minutes.toInt() * 60), onError)
                }) { Text(stringResource(R.string.action_save)) }
            },
            dismissButton = { TextButton(onClick = { adding = false }) { Text(stringResource(R.string.action_cancel)) } },
        )
    }
    deleting?.let { s ->
        ConfirmDialog(
            title = stringResource(R.string.action_delete),
            text = s.name,
            confirm = stringResource(R.string.action_delete),
            destructive = true,
            onConfirm = { deleting = null; vm.deleteSource(s.id, onError) },
            onDismiss = { deleting = null },
        )
    }
}

@Composable
private fun ConfigTab(vm: AdminViewModel) {
    val context = LocalContext.current
    val state by vm.config.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }
    val savedText = stringResource(R.string.admin_saved)
    LoadContent(state, onRetry = { vm.load(6) }) { c ->
        var autoApprove by remember(c) { mutableStateOf(c.autoApprove) }
        var perDay by remember(c) { mutableStateOf(c.systemDecisionsPerUserDay.toString()) }
        var capital by remember(c) { mutableStateOf(c.defaultStartingCapital.toLong().toString()) }
        var universe by remember(c) { mutableStateOf(c.assetUniverse.joinToString(", ")) }
        var defaults by remember(c) { mutableStateOf(c.defaultSymbols.joinToString(", ")) }
        var terms by remember(c) { mutableStateOf(c.termsVersion.toString()) }
        var minVersion by remember(c) { mutableStateOf(c.minAppVersion.toString()) }
        fun list(s: String) = s.split(',', ' ', '\n').map { it.trim().uppercase() }.filter { it.isNotEmpty() }
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SwitchRow(stringResource(R.string.admin_auto_approve), stringResource(R.string.admin_auto_approve_desc), autoApprove, !busy) { autoApprove = it }
            NumberField(stringResource(R.string.admin_per_day), perDay, stringResource(R.string.admin_per_day_hint), decimal = false) { perDay = it }
            NumberField(stringResource(R.string.admin_capital), capital, null) { capital = it }
            OutlinedTextField(universe, { universe = it }, label = { Text(stringResource(R.string.admin_universe)) }, modifier = Modifier.fillMaxWidth())
            OutlinedTextField(defaults, { defaults = it }, label = { Text(stringResource(R.string.admin_default_symbols)) }, modifier = Modifier.fillMaxWidth())
            NumberField(stringResource(R.string.admin_terms_version), terms, stringResource(R.string.admin_terms_hint), decimal = false) { terms = it }
            NumberField(stringResource(R.string.admin_min_version), minVersion, stringResource(R.string.admin_min_version_hint), decimal = false) { minVersion = it }
            Button(
                enabled = !busy && perDay.toIntOrNull() != null && capital.toDoubleOrNull() != null &&
                    terms.toIntOrNull() != null && minVersion.toIntOrNull() != null,
                onClick = {
                    vm.saveConfig(
                        AdminConfigUpdate(
                            autoApprove = autoApprove,
                            systemDecisionsPerUserDay = perDay.toInt(),
                            defaultStartingCapital = capital.toDouble(),
                            assetUniverse = list(universe),
                            defaultSymbols = list(defaults),
                            termsVersion = terms.toInt(),
                            minAppVersion = minVersion.toInt(),
                        ),
                        onDone = { toast(context, savedText) },
                        onError = onError,
                    )
                },
                modifier = Modifier.fillMaxWidth(),
            ) { Text(stringResource(R.string.action_save)) }
        }
    }
}
