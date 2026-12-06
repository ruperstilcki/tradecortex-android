package app.tradecortex.ui.overview

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.R
import app.tradecortex.data.AgentSettings
import app.tradecortex.data.History
import app.tradecortex.data.LlmStatus
import app.tradecortex.data.Portfolio
import app.tradecortex.data.Position
import app.tradecortex.data.PublicConfig
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Labels
import app.tradecortex.ui.common.Load
import app.tradecortex.ui.common.LoadContent
import app.tradecortex.ui.common.Pill
import app.tradecortex.ui.common.Screen
import app.tradecortex.ui.common.SectionCard
import app.tradecortex.ui.common.ValueRow
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.common.appViewModel
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.errorText
import app.tradecortex.ui.common.toLoad
import app.tradecortex.ui.common.toast
import app.tradecortex.ui.theme.PnlColors
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

data class OverviewData(
    val portfolio: Portfolio,
    val settings: AgentSettings,
    val history: History,
    val llm: LlmStatus?,
)

class OverviewViewModel(private val container: AppContainer) : ViewModel() {
    private val stateFlow = MutableStateFlow<Load<OverviewData>>(Load.Loading)
    val state: StateFlow<Load<OverviewData>> = stateFlow
    val refreshing = MutableStateFlow(false)
    val days = MutableStateFlow(30)
    val busy = MutableStateFlow(false)

    fun refresh(silent: Boolean = false) {
        viewModelScope.launch {
            if (!silent) refreshing.value = true
            val result = attempt {
                coroutineScope {
                    val settings = async { container.trading.settings() }
                    val history = async { container.trading.history(days.value) }
                    val llm = async { runCatching { container.llm.status() }.getOrNull() }
                    OverviewData(container.trading.portfolio(), settings.await(), history.await(), llm.await())
                }
            }
            // A silent refresh that fails keeps what is on screen.
            if (result.isSuccess || stateFlow.value !is Load.Ready || !silent) stateFlow.value = result.toLoad()
            refreshing.value = false
        }
    }

    fun setDays(value: Int) {
        days.value = value
        refresh()
    }

    fun start(onError: (Throwable) -> Unit) = act(onError) { container.trading.startAgent() }

    fun stop(closePositions: Boolean, onError: (Throwable) -> Unit, onClosed: (Int, Int) -> Unit) = act(onError) {
        val result = container.trading.stopAgent(closePositions)
        if (closePositions) onClosed(result.closed, result.failed)
    }

    private fun act(onError: (Throwable) -> Unit, block: suspend () -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { block() }.onFailure(onError)
            busy.value = false
            refresh(silent = true)
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun OverviewScreen(onOpenLlm: () -> Unit) {
    val vm = appViewModel { c, _ -> OverviewViewModel(c) }
    val state by vm.state.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val lifecycle = LocalLifecycleOwner.current
    // Fresh numbers whenever the screen is in front, then every 30 s.
    LaunchedEffect(lifecycle) {
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            vm.refresh(silent = vm.state.value is Load.Ready)
            while (true) {
                delay(30_000)
                vm.refresh(silent = true)
            }
        }
    }
    Screen(
        title = stringResource(R.string.app_short_name),
        actions = {
            IconButton(onClick = { vm.refresh() }) { Icon(Icons.Filled.Refresh, stringResource(R.string.action_refresh)) }
        },
    ) { padding ->
        LoadContent(state, onRetry = { vm.refresh() }, modifier = Modifier.padding(padding)) { data ->
            PullToRefreshBox(refreshing, onRefresh = { vm.refresh() }, Modifier.padding(padding).fillMaxSize()) {
                OverviewContent(data, vm, onOpenLlm)
            }
        }
    }
}

@Composable
private fun OverviewContent(data: OverviewData, vm: OverviewViewModel, onOpenLlm: () -> Unit) {
    val config by appContainer().trading.config.collectAsStateWithLifecycle()
    val days by vm.days.collectAsStateWithLifecycle()
    val p = data.portfolio
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item { AgentCard(data, config, vm, onOpenLlm) }
        item {
            SectionCard(title = stringResource(R.string.overview_portfolio)) {
                Text(Format.money(p.equity, p.quote), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Text(
                    "${Format.money(p.pnl, p.quote, signed = true)} (${Format.pct(p.pnlPct, signed = true)})",
                    color = PnlColors.of(p.pnl),
                    style = MaterialTheme.typography.titleSmall,
                )
                Spacer(Modifier.height(8.dp))
                p.benchmarkPnlPct?.let {
                    ValueRow(stringResource(R.string.overview_benchmark), Format.pct(it, signed = true), valueColor = PnlColors.of(it))
                }
                ValueRow(stringResource(R.string.overview_cash), Format.money(p.cash, p.quote))
                ValueRow(stringResource(R.string.overview_exposure), Format.money(p.exposure, p.quote))
                ValueRow(stringResource(R.string.overview_start), Format.money(p.startingCapital, p.quote))
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(7, 30, 90).forEach { d ->
                        FilterChip(selected = days == d, onClick = { vm.setDays(d) }, label = { Text(stringResource(R.string.days_short, d)) })
                    }
                }
                Spacer(Modifier.height(8.dp))
                val points = data.history.points
                EquityChart(points, data.history.startingCapital, p.quote)
            }
        }
        item {
            Text(
                stringResource(R.string.overview_positions, p.positions.size),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.padding(top = 4.dp),
            )
        }
        if (p.positions.isEmpty()) {
            item {
                Text(
                    stringResource(R.string.overview_no_positions),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        items(p.positions, key = { it.id }) { PositionCard(it, p.quote) }
        item {
            Text(
                stringResource(R.string.paper_notice),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 8.dp),
            )
        }
    }
}

@Composable
fun agentStatusColor(status: String): Color = when (status) {
    "running" -> PnlColors.profit
    "paused_daily_loss", "waiting_llm" -> MaterialTheme.colorScheme.tertiary
    "stopped_drawdown" -> PnlColors.loss
    else -> MaterialTheme.colorScheme.onSurfaceVariant
}

@Composable
private fun AgentCard(data: OverviewData, config: PublicConfig?, vm: OverviewViewModel, onOpenLlm: () -> Unit) {
    val context = LocalContext.current
    val resources = LocalResources.current
    val busy by vm.busy.collectAsStateWithLifecycle()
    val s = data.settings
    val agent = s.agent
    var stopDialog by remember { mutableStateOf(false) }
    val exchange = config?.exchanges?.firstOrNull { it.id == s.exchangeId }?.name ?: s.exchangeId
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }

    SectionCard(title = stringResource(R.string.overview_agent)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Pill(stringResource(Labels.agentStatus(agent.status)), agentStatusColor(agent.status))
            Spacer(Modifier.width(8.dp))
            Text(
                "$exchange · ${stringResource(Labels.plan(s.plan))}",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.height(6.dp))
        when (agent.status) {
            "paused_daily_loss" -> agent.pausedUntil?.let { Text(stringResource(R.string.agent_paused_until, Format.dateTime(it))) }
            "waiting_llm" -> agent.llmUnavailableUntil?.let {
                val res = if (s.allowEntriesWithoutLlm) R.string.agent_llm_until_alone else R.string.agent_llm_until
                Text(stringResource(res, Format.dateTime(it)))
            }
            "stopped_drawdown" -> Text(stringResource(R.string.agent_drawdown_text))
            "running" -> agent.lastRunAt?.let {
                Text(
                    stringResource(R.string.agent_last_run, Format.relative(it)),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        val llm = data.llm
        if (llm != null && llm.activeModel == null) {
            Spacer(Modifier.height(8.dp))
            Row(
                Modifier.fillMaxWidth().clickable(onClick = onOpenLlm).padding(vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(Icons.Outlined.WarningAmber, contentDescription = null, tint = MaterialTheme.colorScheme.tertiary)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.agent_no_llm), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            }
        } else if (llm?.activeModel != null) {
            Text(
                stringResource(R.string.agent_model, llm.activeModel),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.height(12.dp))
        if (agent.enabled) {
            OutlinedButton(onClick = { stopDialog = true }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.Stop, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.agent_stop))
            }
        } else {
            Button(onClick = { vm.start(onError) }, enabled = !busy, modifier = Modifier.fillMaxWidth()) {
                Icon(Icons.Filled.PlayArrow, contentDescription = null)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.agent_start))
            }
        }
    }

    if (stopDialog) {
        var close by remember { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = { stopDialog = false },
            title = { Text(stringResource(R.string.agent_stop_title)) },
            text = {
                Column {
                    Text(stringResource(R.string.agent_stop_text))
                    if (data.portfolio.positions.isNotEmpty()) {
                        Row(Modifier.clickable { close = !close }, verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(close, onCheckedChange = { close = it })
                            Text(stringResource(R.string.agent_stop_close, data.portfolio.positions.size))
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    stopDialog = false
                    vm.stop(close, onError) { closed, failed ->
                        toast(context, resources.getString(R.string.agent_closed_result, closed, failed))
                    }
                }) { Text(stringResource(R.string.agent_stop)) }
            },
            dismissButton = { TextButton(onClick = { stopDialog = false }) { Text(stringResource(R.string.action_cancel)) } },
        )
    }
}

@Composable
private fun PositionCard(pos: Position, quote: String) {
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(pos.asset, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Column(horizontalAlignment = Alignment.End) {
                Text(Format.money(pos.pnl, quote, signed = true), color = PnlColors.of(pos.pnl), fontWeight = FontWeight.SemiBold)
                Text(Format.pct(pos.pnlPct, signed = true), color = PnlColors.of(pos.pnl), style = MaterialTheme.typography.bodySmall)
            }
        }
        Spacer(Modifier.height(6.dp))
        ValueRow(stringResource(R.string.position_qty), Format.qty(pos.qty))
        ValueRow(stringResource(R.string.position_entry), Format.price(pos.entryPrice))
        ValueRow(
            stringResource(R.string.position_price),
            Format.price(pos.price) + if (pos.stale) " · " + stringResource(R.string.position_stale) else "",
        )
        ValueRow(stringResource(R.string.position_value), Format.money(pos.value, quote))
        ValueRow(stringResource(R.string.position_sl), Format.price(pos.stopLoss), valueColor = PnlColors.loss)
        ValueRow(stringResource(R.string.position_tp), Format.price(pos.takeProfit), valueColor = PnlColors.profit)
        ValueRow(stringResource(R.string.position_time_stop), Format.dateTime(pos.timeStopAt))
        ValueRow(stringResource(R.string.position_opened), Format.dateTime(pos.openedAt))
    }
}
