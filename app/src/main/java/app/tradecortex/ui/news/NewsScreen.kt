package app.tradecortex.ui.news

import androidx.compose.foundation.clickable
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
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.R
import app.tradecortex.data.FearGreed
import app.tradecortex.data.NewsItem
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Load
import app.tradecortex.ui.common.LoadContent
import app.tradecortex.ui.common.Pill
import app.tradecortex.ui.common.Screen
import app.tradecortex.ui.common.SectionCard
import app.tradecortex.ui.common.appViewModel
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.openUrl
import app.tradecortex.ui.common.toLoad
import app.tradecortex.ui.theme.PnlColors
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

class NewsViewModel(private val container: AppContainer) : ViewModel() {
    val state = MutableStateFlow<Load<List<NewsItem>>>(Load.Loading)
    val fearGreed = MutableStateFlow<FearGreed?>(null)
    val refreshing = MutableStateFlow(false)
    val all = MutableStateFlow(false)
    val hasMore = MutableStateFlow(false)
    private var loadingMore = false

    fun refresh(spinner: Boolean = true) {
        viewModelScope.launch {
            if (spinner) refreshing.value = true
            val result = attempt { container.trading.news(all = all.value) }
            result.onSuccess {
                fearGreed.value = it.fearGreed
                hasMore.value = it.items.size >= PAGE
            }
            state.value = result.map { it.items }.toLoad()
            refreshing.value = false
        }
    }

    fun setAll(value: Boolean) {
        all.value = value
        state.value = Load.Loading
        refresh(spinner = false)
    }

    fun more() {
        val current = (state.value as? Load.Ready)?.data ?: return
        if (loadingMore || current.isEmpty()) return
        loadingMore = true
        viewModelScope.launch {
            attempt { container.trading.news(before = current.last().id, all = all.value) }.onSuccess {
                state.value = Load.Ready(current + it.items)
                hasMore.value = it.items.size >= PAGE
            }
            loadingMore = false
        }
    }

    companion object {
        const val PAGE = 30
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun NewsScreen() {
    val vm = appViewModel { c, _ -> NewsViewModel(c) }
    LaunchedEffect(Unit) { vm.refresh(spinner = false) }
    val state by vm.state.collectAsStateWithLifecycle()
    val refreshing by vm.refreshing.collectAsStateWithLifecycle()
    val all by vm.all.collectAsStateWithLifecycle()
    val fearGreed by vm.fearGreed.collectAsStateWithLifecycle()
    val hasMore by vm.hasMore.collectAsStateWithLifecycle()

    Screen(title = stringResource(R.string.tab_news)) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = !all, onClick = { vm.setAll(false) }, label = { Text(stringResource(R.string.news_relevant)) })
                FilterChip(selected = all, onClick = { vm.setAll(true) }, label = { Text(stringResource(R.string.news_all)) })
            }
            LoadContent(state, onRetry = { vm.refresh() }) { items ->
                PullToRefreshBox(refreshing, onRefresh = { vm.refresh() }, Modifier.fillMaxSize()) {
                    LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        fearGreed?.let { fg -> item { FearGreedCard(fg) } }
                        if (items.isEmpty()) {
                            item { Text(stringResource(R.string.news_empty), color = MaterialTheme.colorScheme.onSurfaceVariant) }
                        }
                        items(items, key = { it.id }) { NewsCard(it) }
                        if (hasMore) {
                            item {
                                LaunchedEffect(items.size) { vm.more() }
                                TextButton(onClick = vm::more, modifier = Modifier.fillMaxWidth()) {
                                    Text(stringResource(R.string.action_load_more))
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun FearGreedCard(fg: FearGreed) {
    SectionCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.news_fear_greed), style = MaterialTheme.typography.titleSmall)
                fg.label?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            }
            Text(
                fg.value.toInt().toString(),
                style = MaterialTheme.typography.headlineMedium,
                fontWeight = FontWeight.Bold,
                color = PnlColors.of(fg.value - 50),
            )
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun NewsCard(n: NewsItem) {
    val context = LocalContext.current
    SectionCard(Modifier.let { m -> n.url?.let { url -> m.clickable { openUrl(context, url) } } ?: m }) {
        Text(
            listOfNotNull(n.source, n.publishedAt?.let { Format.relative(it) }).joinToString(" · ") +
                if (n.duplicates > 0) " · " + pluralStringResource(R.plurals.news_sources_more, n.duplicates, n.duplicates) else "",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Spacer(Modifier.height(4.dp))
        Text(n.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
        n.summary?.takeIf { it.isNotBlank() && it != n.title }?.let {
            Spacer(Modifier.height(4.dp))
            Text(it, style = MaterialTheme.typography.bodyMedium)
        }
        when (n.status) {
            "pending" -> Text(stringResource(R.string.news_pending), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.tertiary)
            "skipped" -> Text(stringResource(R.string.news_skipped), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (n.signals.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                n.signals.forEach { s ->
                    val arrow = when {
                        s.direction > 0 -> "▲"
                        s.direction < 0 -> "▼"
                        else -> "•"
                    }
                    val asset = if (s.asset == "MARKET") stringResource(R.string.news_market) else s.asset
                    Pill("$asset $arrow ${s.impact}/5 · ${Format.prob(s.confidence)}", PnlColors.of(s.direction.toDouble()))
                }
            }
        }
    }
}
