package app.tradecortex.ui.decisions

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.PrimaryTabRow
import androidx.compose.material3.Tab
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.R
import app.tradecortex.data.Assessment
import app.tradecortex.data.Decision
import app.tradecortex.data.Trade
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
import app.tradecortex.ui.common.openUrl
import app.tradecortex.ui.common.toLoad
import app.tradecortex.ui.theme.PnlColors
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonPrimitive

/** A list that loads 50 at a time, newest first. */
class Paged<T>(private val id: (T) -> Long, private val fetch: suspend (Long?) -> List<T>) {
    val state = MutableStateFlow<Load<List<T>>>(Load.Loading)
    val refreshing = MutableStateFlow(false)
    val hasMore = MutableStateFlow(false)
    private var loadingMore = false

    suspend fun refresh(showSpinner: Boolean) {
        if (showSpinner) refreshing.value = true
        val result = attempt { fetch(null) }
        state.value = result.toLoad()
        hasMore.value = (result.getOrNull()?.size ?: 0) >= PAGE
        refreshing.value = false
    }

    suspend fun more() {
        val current = (state.value as? Load.Ready)?.data ?: return
        if (loadingMore || current.isEmpty()) return
        loadingMore = true
        attempt { fetch(id(current.last())) }.onSuccess { next ->
            state.value = Load.Ready(current + next)
            hasMore.value = next.size >= PAGE
        }
        loadingMore = false
    }

    companion object {
        const val PAGE = 50
    }
}

class DecisionsViewModel(private val container: AppContainer) : ViewModel() {
    val decisions = Paged<Decision>({ it.id }) { container.trading.decisions(it) }
    val trades = Paged<Trade>({ it.id }) { container.trading.trades(it) }
    val assessments = MutableStateFlow<Load<List<Assessment>>>(Load.Loading)
    val assessmentsRefreshing = MutableStateFlow(false)

    fun refresh(tab: Int, spinner: Boolean = true) {
        viewModelScope.launch {
            when (tab) {
                0 -> decisions.refresh(spinner)
                1 -> trades.refresh(spinner)
                else -> {
                    if (spinner) assessmentsRefreshing.value = true
                    assessments.value = attempt { container.trading.assessments() }.toLoad()
                    assessmentsRefreshing.value = false
                }
            }
        }
    }

    fun more(tab: Int) {
        viewModelScope.launch { if (tab == 0) decisions.more() else trades.more() }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DecisionsScreen() {
    val vm = appViewModel { c, _ -> DecisionsViewModel(c) }
    var tab by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(tab) { vm.refresh(tab, spinner = false) }
    Screen(title = stringResource(R.string.tab_decisions)) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            PrimaryTabRow(selectedTabIndex = tab) {
                listOf(R.string.decisions_tab, R.string.trades_tab, R.string.assessments_tab).forEachIndexed { i, label ->
                    Tab(selected = tab == i, onClick = { tab = i }, text = { Text(stringResource(label)) })
                }
            }
            when (tab) {
                0 -> PagedList(vm.decisions, { vm.refresh(0) }, { vm.more(0) }, R.string.decisions_empty) { DecisionCard(it) }
                1 -> PagedList(vm.trades, { vm.refresh(1) }, { vm.more(1) }, R.string.trades_empty) { TradeCard(it) }
                else -> {
                    val state by vm.assessments.collectAsStateWithLifecycle()
                    val refreshing by vm.assessmentsRefreshing.collectAsStateWithLifecycle()
                    LoadContent(state, onRetry = { vm.refresh(2) }) { items ->
                        PullToRefreshBox(refreshing, onRefresh = { vm.refresh(2) }, Modifier.fillMaxSize()) {
                            LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                                item {
                                    Text(
                                        stringResource(R.string.assessments_help),
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                                if (items.isEmpty()) item { Text(stringResource(R.string.assessments_empty)) }
                                items(items, key = { it.asset }) { AssessmentCard(it) }
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun <T> PagedList(
    paged: Paged<T>,
    onRefresh: () -> Unit,
    onMore: () -> Unit,
    emptyRes: Int,
    item: @Composable (T) -> Unit,
) {
    val state by paged.state.collectAsStateWithLifecycle()
    val refreshing by paged.refreshing.collectAsStateWithLifecycle()
    val hasMore by paged.hasMore.collectAsStateWithLifecycle()
    LoadContent(state, onRetry = onRefresh) { list ->
        PullToRefreshBox(refreshing, onRefresh = onRefresh, Modifier.fillMaxSize()) {
            LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (list.isEmpty()) {
                    item {
                        Text(stringResource(emptyRes), color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
                items(list) { item(it) }
                if (hasMore) {
                    item {
                        LaunchedEffect(list.size) { onMore() }
                        TextButton(onClick = onMore, modifier = Modifier.fillMaxWidth()) { Text(stringResource(R.string.action_load_more)) }
                    }
                }
            }
        }
    }
}

@Composable
private fun decisionColor(status: String): Color = when (status) {
    "executed" -> PnlColors.profit
    "vetoed", "failed" -> PnlColors.loss
    "blocked", "skipped" -> MaterialTheme.colorScheme.tertiary
    else -> MaterialTheme.colorScheme.onSurfaceVariant
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DecisionCard(d: Decision) {
    val context = LocalContext.current
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(if (d.action == "buy") R.string.action_buy else R.string.action_sell) + " " + d.symbol,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f),
            )
            Pill(stringResource(Labels.decisionStatus(d.status)), decisionColor(d.status))
        }
        Text(Format.dateTime(d.createdAt), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Labels.statusDetail(d.statusDetail, d.status)?.let {
            Spacer(Modifier.height(4.dp))
            Text(stringResource(it), style = MaterialTheme.typography.bodyMedium)
        }
        Spacer(Modifier.height(6.dp))
        if (d.p != null && d.pBreakeven != null) ProbabilityBar(d.p, d.pBreakeven)
        d.ev?.let { ValueRow(stringResource(R.string.decision_ev), Format.pct(it, signed = true), valueColor = PnlColors.of(it)) }
        if (d.slPct != null && d.tpPct != null) {
            ValueRow(stringResource(R.string.decision_sl_tp), "−${Format.pct(d.slPct)} / +${Format.pct(d.tpPct)}")
        }
        d.notional?.let { ValueRow(stringResource(R.string.decision_notional), Format.price(it)) }
        if (d.llmReason != null) {
            Spacer(Modifier.height(6.dp))
            Text(
                stringResource(R.string.decision_llm, d.llmModel ?: "AI"),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(d.llmReason, style = MaterialTheme.typography.bodyMedium)
        }
        if (d.news.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text(stringResource(R.string.decision_news), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
            d.news.forEach { n ->
                Text(
                    "• ${n.title}",
                    style = MaterialTheme.typography.bodySmall,
                    textDecoration = if (n.url != null) TextDecoration.Underline else null,
                    modifier = Modifier.padding(vertical = 2.dp).let { m -> n.url?.let { url -> m.clickable { openUrl(context, url) } } ?: m },
                )
            }
        }
        FeatureChips(d.features)
        if (d.outcome != null) {
            Spacer(Modifier.height(6.dp))
            ValueRow(
                stringResource(R.string.decision_outcome, stringResource(Labels.exitReason(d.outcome))),
                d.outcomePnl?.let { Format.signed(it) } ?: "—",
                valueColor = PnlColors.of(d.outcomePnl),
            )
        }
    }
}

/** p against the break-even probability: the agent buys only when p is clearly right of the mark. */
@Composable
fun ProbabilityBar(p: Double, breakeven: Double) {
    val good = p > breakeven
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
        Row {
            Text(stringResource(R.string.prob_label, Format.prob(p)), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            Text(
                stringResource(R.string.prob_breakeven, Format.prob(breakeven)),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.height(4.dp))
        Box(
            Modifier.fillMaxWidth().height(10.dp).clip(RoundedCornerShape(5.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant),
        ) {
            Box(
                Modifier.fillMaxWidth(p.toFloat().coerceIn(0f, 1f)).fillMaxHeight()
                    .background(if (good) PnlColors.profit else MaterialTheme.colorScheme.outline),
            )
            Box(Modifier.fillMaxWidth(breakeven.toFloat().coerceIn(0f, 1f)).fillMaxHeight()) {
                Box(
                    Modifier.align(Alignment.CenterEnd).offset(x = 1.dp).width(2.dp).fillMaxHeight()
                        .background(MaterialTheme.colorScheme.onSurface),
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun FeatureChips(features: JsonObject) {
    val values = features.mapNotNull { (k, v) -> runCatching { v.jsonPrimitive.doubleOrNull }.getOrNull()?.let { k to it } }
        .filter { (_, v) -> kotlin.math.abs(v) >= 0.05 }
    if (values.isEmpty()) return
    Spacer(Modifier.height(6.dp))
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        values.forEach { (k, v) -> Pill("${stringResource(Labels.feature(k))} ${Format.signed(v)}", PnlColors.of(v)) }
    }
}

@Composable
private fun TradeCard(t: Trade) {
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                stringResource(if (t.side == "buy") R.string.action_buy else R.string.action_sell) + " " + t.symbol,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f),
            )
            t.pnl?.let { Text(Format.signed(it), color = PnlColors.of(it), fontWeight = FontWeight.SemiBold) }
        }
        Text(Format.dateTime(t.createdAt), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(4.dp))
        ValueRow(stringResource(R.string.trade_qty_price), "${Format.qty(t.qty)} @ ${Format.price(t.price)}")
        ValueRow(stringResource(R.string.trade_notional), Format.price(t.notional))
        ValueRow(stringResource(R.string.trade_fee), Format.price(t.fee))
        if (t.side == "sell") ValueRow(stringResource(R.string.trade_reason), stringResource(Labels.exitReason(t.reason)))
    }
}

@Composable
private fun AssessmentCard(a: Assessment) {
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(a.asset, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            a.price?.let { Text(Format.price(it), style = MaterialTheme.typography.bodyMedium) }
        }
        if (a.p != null && a.pBreakeven != null) ProbabilityBar(a.p, a.pBreakeven)
        a.ev?.let { ValueRow(stringResource(R.string.decision_ev), Format.pct(it, signed = true), valueColor = PnlColors.of(it)) }
        a.news?.let { ValueRow(stringResource(R.string.feature_news), Format.signed(it), valueColor = PnlColors.of(it)) }
        FeatureChips(a.features)
        a.updatedAt?.let {
            Text(
                stringResource(R.string.assessment_updated, Format.relative(it)),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}
