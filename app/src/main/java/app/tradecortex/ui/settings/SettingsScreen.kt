package app.tradecortex.ui.settings

import android.Manifest
import android.os.Build
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import app.tradecortex.AppLocale
import app.tradecortex.BuildConfig
import app.tradecortex.R
import app.tradecortex.data.AgentSettings
import app.tradecortex.data.Me
import app.tradecortex.data.PublicConfig
import app.tradecortex.data.RiskUpdate
import app.tradecortex.data.SettingsUpdate
import app.tradecortex.notify.Notifications
import app.tradecortex.ui.common.ConfirmDialog
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Labels
import app.tradecortex.ui.common.LoadContent
import app.tradecortex.ui.common.Screen
import app.tradecortex.ui.common.SectionCard
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.common.appViewModel
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.errorText
import app.tradecortex.ui.common.openUrl
import app.tradecortex.ui.common.toast
import kotlinx.coroutines.launch

private enum class SettingsDialog { Exchange, Plan, Risk, Coins, Reset, Delete, SignOut }

@Composable
fun SettingsScreen(me: Me, onOpenLlm: () -> Unit, onOpenAdmin: () -> Unit) {
    val vm = appViewModel { c, _ -> SettingsViewModel(c) }
    val context = LocalContext.current
    LaunchedEffect(Unit) { vm.load() }
    val state by vm.state.collectAsStateWithLifecycle()
    val config by appContainer().trading.config.collectAsStateWithLifecycle()

    Screen(title = stringResource(R.string.tab_settings)) { padding ->
        LoadContent(state, onRetry = vm::load, modifier = Modifier.padding(padding)) { data ->
            LaunchedEffect(Unit) { vm.syncLanguage(AppLocale.serverLanguage(context)) }
            SettingsContent(
                Modifier.padding(padding),
                me, data, config ?: PublicConfig(), vm, onOpenLlm, onOpenAdmin,
            )
        }
    }
}

@Composable
private fun SettingsContent(
    modifier: Modifier,
    me: Me,
    data: SettingsData,
    config: PublicConfig,
    vm: SettingsViewModel,
    onOpenLlm: () -> Unit,
    onOpenAdmin: () -> Unit,
) {
    val context = LocalContext.current
    val activity = LocalActivity.current
    val container = appContainer()
    val scope = rememberCoroutineScope()
    val s = data.settings
    val busy by vm.busy.collectAsStateWithLifecycle()
    val conflict by vm.exchangeConflict.collectAsStateWithLifecycle()
    var dialog by remember { mutableStateOf<SettingsDialog?>(null) }
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }
    val update: (SettingsUpdate) -> Unit = { vm.update(it, onError) }
    val exchange = config.exchanges.firstOrNull { it.id == s.exchangeId }
    val resetDone = stringResource(R.string.settings_reset_done)

    Column(
        modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        SectionCard(title = stringResource(R.string.settings_agent)) {
            NavRow(
                stringResource(R.string.settings_exchange),
                exchange?.let { "${it.name} · ${stringResource(R.string.fee_taker, Format.pct(it.takerFee))}" } ?: s.exchangeId,
            ) { dialog = SettingsDialog.Exchange }
            NavRow(stringResource(R.string.settings_plan), stringResource(Labels.plan(s.plan))) { dialog = SettingsDialog.Plan }
            Text(stringResource(R.string.settings_risk), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(top = 8.dp))
            Spacer(Modifier.height(6.dp))
            RiskProfileRow(s.riskProfile, enabled = !busy) { update(SettingsUpdate(riskProfile = it)) }
            NavRow(
                stringResource(R.string.settings_risk_limits),
                stringResource(R.string.settings_risk_summary, Format.pct(s.risk.riskPerTrade), s.risk.maxOpenPositions, Format.pct(s.risk.maxDrawdown, decimals = 0)),
            ) { dialog = SettingsDialog.Risk }
            NavRow(stringResource(R.string.settings_coins), s.symbols.joinToString(", ")) { dialog = SettingsDialog.Coins }
            HorizontalDivider(Modifier.padding(vertical = 8.dp))
            SwitchRow(stringResource(R.string.settings_trailing), stringResource(R.string.settings_trailing_desc), s.trailingStop, !busy) {
                update(SettingsUpdate(trailingStop = it))
            }
            SwitchRow(stringResource(R.string.settings_requires_news), stringResource(R.string.settings_requires_news_desc), s.entryRequiresNews, !busy) {
                update(SettingsUpdate(entryRequiresNews = it))
            }
            SwitchRow(stringResource(R.string.settings_without_llm), stringResource(R.string.settings_without_llm_desc), s.allowEntriesWithoutLlm, !busy) {
                update(SettingsUpdate(allowEntriesWithoutLlm = it))
            }
            if (exchange?.discountName != null) {
                SwitchRow(
                    stringResource(R.string.settings_discount, exchange.discountName),
                    stringResource(R.string.settings_discount_desc, Format.pct(exchange.discountRate ?: 0.0, decimals = 0)),
                    s.bnbDiscount, !busy,
                ) { update(SettingsUpdate(bnbDiscount = it)) }
            }
        }

        SectionCard(title = stringResource(R.string.settings_ai)) {
            val llm = data.llm
            NavRow(
                stringResource(R.string.settings_ai_models),
                when {
                    llm == null -> ""
                    llm.activeModel != null -> stringResource(R.string.agent_model, llm.activeModel)
                    else -> stringResource(R.string.llm_none_available)
                },
                onClick = onOpenLlm,
            )
        }

        SectionCard(title = stringResource(R.string.settings_portfolio)) {
            Text(stringResource(R.string.settings_reset_desc), style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = { dialog = SettingsDialog.Reset }, enabled = !busy) {
                Text(stringResource(R.string.settings_reset), color = MaterialTheme.colorScheme.error)
            }
        }

        NotificationSection()

        SectionCard(title = stringResource(R.string.settings_language)) {
            var current by remember { mutableStateOf(AppLocale.current(context)) }
            listOf(
                AppLocale.SYSTEM to R.string.language_system,
                "en" to R.string.language_en,
                "sr-Latn" to R.string.language_sr,
            ).forEach { (tag, label) ->
                RadioRow(stringResource(label), selected = current == tag) {
                    current = tag
                    val serverLang = if (tag == AppLocale.SYSTEM) null else if (tag.startsWith("sr")) "sr" else "en"
                    serverLang?.let { update(SettingsUpdate(language = it)) }
                    activity?.let { AppLocale.set(it, container.settings, tag) }
                }
            }
        }

        SectionCard(title = stringResource(R.string.settings_about)) {
            NavRow(stringResource(R.string.legal_privacy), "") { openUrl(context, "${BuildConfig.LEGAL_BASE_URL}/privacy.html") }
            NavRow(stringResource(R.string.legal_terms), "") { openUrl(context, "${BuildConfig.LEGAL_BASE_URL}/terms.html") }
            Text(
                stringResource(R.string.settings_version, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(4.dp))
            Text(stringResource(R.string.paper_notice), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }

        if (me.isAdmin) {
            SectionCard(title = stringResource(R.string.admin_title)) {
                NavRow(stringResource(R.string.admin_open), "", onClick = onOpenAdmin)
            }
        }

        SectionCard(title = stringResource(R.string.settings_account)) {
            Text(me.email, style = MaterialTheme.typography.bodyMedium)
            TextButton(onClick = { dialog = SettingsDialog.SignOut }) { Text(stringResource(R.string.action_sign_out)) }
            TextButton(onClick = { dialog = SettingsDialog.Delete }) {
                Text(stringResource(R.string.settings_delete_account), color = MaterialTheme.colorScheme.error)
            }
        }
    }

    when (dialog) {
        SettingsDialog.Exchange -> ChoiceDialog(
            title = stringResource(R.string.settings_exchange),
            options = config.exchanges.map { e ->
                e.id to "${e.name} — ${stringResource(R.string.fee_maker_taker, Format.pct(e.makerFee, decimals = 3), Format.pct(e.takerFee, decimals = 3))} · ${e.quote}"
            },
            selected = s.exchangeId,
            note = stringResource(R.string.settings_exchange_note),
            onSelect = {
                dialog = null
                if (it != s.exchangeId) vm.switchExchange(it, closePositions = false, onError)
            },
            onDismiss = { dialog = null },
        )
        SettingsDialog.Plan -> ChoiceDialog(
            title = stringResource(R.string.settings_plan),
            options = config.plans.map { it.id to stringResource(Labels.plan(it.id)) + "\n" + stringResource(Labels.planDescription(it.id)) },
            selected = s.plan,
            note = null,
            onSelect = {
                dialog = null
                if (it != s.plan) update(SettingsUpdate(plan = it))
            },
            onDismiss = { dialog = null },
        )
        SettingsDialog.Risk -> RiskDialog(s, onSave = { dialog = null; update(SettingsUpdate(risk = it)) }, onDismiss = { dialog = null })
        SettingsDialog.Coins -> CoinsDialog(
            universe = config.assetUniverse,
            selected = s.symbols,
            onSave = { dialog = null; update(SettingsUpdate(symbols = it)) },
            onDismiss = { dialog = null },
        )
        SettingsDialog.Reset -> ResetDialog(
            onReset = { capital ->
                dialog = null
                vm.resetPortfolio(capital, onDone = { toast(context, resetDone) }, onError)
            },
            onDismiss = { dialog = null },
        )
        SettingsDialog.SignOut -> ConfirmDialog(
            title = stringResource(R.string.action_sign_out),
            text = stringResource(R.string.settings_sign_out_text),
            confirm = stringResource(R.string.action_sign_out),
            onConfirm = {
                dialog = null
                scope.launch { container.auth.signOut(activity) }
            },
            onDismiss = { dialog = null },
        )
        SettingsDialog.Delete -> ConfirmDialog(
            title = stringResource(R.string.settings_delete_account),
            text = stringResource(R.string.settings_delete_text),
            confirm = stringResource(R.string.action_delete),
            destructive = true,
            onConfirm = {
                dialog = null
                scope.launch { attempt { container.auth.deleteAccount(activity) }.onFailure(onError) }
            },
            onDismiss = { dialog = null },
        )
        null -> Unit
    }

    conflict?.let { target ->
        val name = config.exchanges.firstOrNull { it.id == target }?.name ?: target
        ConfirmDialog(
            title = stringResource(R.string.exchange_conflict_title),
            text = stringResource(R.string.exchange_conflict_text, name),
            confirm = stringResource(R.string.exchange_conflict_confirm),
            destructive = true,
            onConfirm = { vm.switchExchange(target, closePositions = true, onError) },
            onDismiss = { vm.exchangeConflict.value = null },
        )
    }
}

@Composable
private fun NotificationSection() {
    val context = LocalContext.current
    val settings = appContainer().settings
    var trades by remember { mutableStateOf(settings.notifyTrades) }
    var agent by remember { mutableStateOf(settings.notifyAgent) }
    var allowed by remember { mutableStateOf(Notifications.canPost(context)) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed = Notifications.canPost(context) }
    fun ensurePermission() {
        if (!allowed && Build.VERSION.SDK_INT >= 33) permission.launch(Manifest.permission.POST_NOTIFICATIONS)
    }
    SectionCard(title = stringResource(R.string.settings_notifications)) {
        SwitchRow(stringResource(R.string.settings_notify_trades), null, trades, true) {
            trades = it
            settings.notifyTrades = it
            if (it) ensurePermission()
        }
        SwitchRow(stringResource(R.string.settings_notify_agent), null, agent, true) {
            agent = it
            settings.notifyAgent = it
            if (it) ensurePermission()
        }
        if (!allowed && (trades || agent)) {
            Text(stringResource(R.string.settings_notify_blocked), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
            if (Build.VERSION.SDK_INT >= 33) TextButton(onClick = ::ensurePermission) { Text(stringResource(R.string.settings_notify_allow)) }
        }
        Text(stringResource(R.string.settings_notify_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
fun NavRow(title: String, value: String, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(onClick = onClick).padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (value.isNotEmpty()) {
                Text(value, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, contentDescription = null)
    }
}

@Composable
fun SwitchRow(title: String, description: String?, checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().clickable(enabled = enabled) { onChange(!checked) }.padding(vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            description?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
        Spacer(Modifier.width(12.dp))
        Switch(checked = checked, onCheckedChange = onChange, enabled = enabled)
    }
}

@Composable
private fun RadioRow(text: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().selectable(selected = selected, onClick = onClick).padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(selected = selected, onClick = null)
        Spacer(Modifier.width(12.dp))
        Text(text, style = MaterialTheme.typography.bodyLarge)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RiskProfileRow(selected: String, enabled: Boolean, onSelect: (String) -> Unit) {
    val profiles = listOf("conservative", "moderate", "aggressive")
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        profiles.forEachIndexed { i, id ->
            SegmentedButton(
                selected = selected == id,
                onClick = { onSelect(id) },
                enabled = enabled,
                shape = SegmentedButtonDefaults.itemShape(i, profiles.size),
            ) { Text(stringResource(Labels.riskProfile(id)), maxLines = 1) }
        }
    }
    if (selected == "custom") {
        Text(stringResource(R.string.risk_custom_active), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.tertiary)
    }
}

@Composable
private fun ChoiceDialog(
    title: String,
    options: List<Pair<String, String>>,
    selected: String,
    note: String?,
    onSelect: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                options.forEach { (id, label) ->
                    Row(
                        Modifier.fillMaxWidth().selectable(selected = id == selected) { onSelect(id) }.padding(vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        RadioButton(selected = id == selected, onClick = null)
                        Spacer(Modifier.width(12.dp))
                        Text(label, style = MaterialTheme.typography.bodyMedium)
                    }
                }
                note?.let {
                    Spacer(Modifier.height(8.dp))
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_close)) } },
    )
}

/** Percent text field ↔ fraction. */
private fun pctText(fraction: Double): String = Format.signed(fraction * 100, 2).removePrefix("+")
    .replace(',', '.').trimEnd('0').trimEnd('.')

private fun parsePct(text: String): Double? = text.replace(',', '.').trim().toDoubleOrNull()?.div(100)

@Composable
private fun RiskDialog(s: AgentSettings, onSave: (RiskUpdate) -> Unit, onDismiss: () -> Unit) {
    val r = s.risk
    var riskPerTrade by remember { mutableStateOf(pctText(r.riskPerTrade)) }
    var maxPosition by remember { mutableStateOf(pctText(r.maxPosition)) }
    var maxOpen by remember { mutableStateOf(r.maxOpenPositions.toString()) }
    var minEdge by remember { mutableStateOf(pctText(r.minEdge)) }
    var dailyLoss by remember { mutableStateOf(pctText(r.dailyLossLimit)) }
    var drawdown by remember { mutableStateOf(pctText(r.maxDrawdown)) }
    var exposure by remember { mutableStateOf(pctText(r.maxExposure)) }
    val values = listOf(riskPerTrade, maxPosition, minEdge, dailyLoss, drawdown, exposure).map(::parsePct)
    val open = maxOpen.trim().toIntOrNull()
    val valid = values.all { it != null } && open != null

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.settings_risk_limits)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.risk_dialog_note), style = MaterialTheme.typography.bodySmall)
                NumberField(stringResource(R.string.risk_per_trade), riskPerTrade, "0.1–5 %") { riskPerTrade = it }
                NumberField(stringResource(R.string.risk_max_position), maxPosition, "1–100 %") { maxPosition = it }
                NumberField(stringResource(R.string.risk_max_open), maxOpen, "1–20", decimal = false) { maxOpen = it }
                NumberField(stringResource(R.string.risk_min_edge), minEdge, "0–30 %") { minEdge = it }
                NumberField(stringResource(R.string.risk_daily_loss), dailyLoss, "0.5–50 %") { dailyLoss = it }
                NumberField(stringResource(R.string.risk_drawdown), drawdown, "2–90 %") { drawdown = it }
                NumberField(stringResource(R.string.risk_exposure), exposure, "5–100 %") { exposure = it }
            }
        },
        confirmButton = {
            TextButton(enabled = valid, onClick = {
                onSave(
                    RiskUpdate(
                        riskPerTrade = values[0], maxPosition = values[1], maxOpenPositions = open, minEdge = values[2],
                        dailyLossLimit = values[3], maxDrawdown = values[4], maxExposure = values[5],
                    ),
                )
            }) { Text(stringResource(R.string.action_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}

@Composable
fun NumberField(label: String, value: String, hint: String?, decimal: Boolean = true, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        supportingText = hint?.let { { Text(it) } },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = if (decimal) KeyboardType.Decimal else KeyboardType.Number),
        modifier = Modifier.fillMaxWidth(),
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun CoinsDialog(universe: List<String>, selected: List<String>, onSave: (List<String>) -> Unit, onDismiss: () -> Unit) {
    val chosen = remember { mutableStateListOf(*selected.toTypedArray()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.settings_coins)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(stringResource(R.string.coins_note), style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(8.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    universe.forEach { asset ->
                        val on = asset in chosen
                        FilterChip(
                            selected = on,
                            onClick = { if (on) chosen.remove(asset) else chosen.add(asset) },
                            label = { Text(asset, fontWeight = if (on) FontWeight.SemiBold else FontWeight.Normal) },
                        )
                    }
                }
            }
        },
        confirmButton = {
            TextButton(enabled = chosen.isNotEmpty(), onClick = { onSave(chosen.toList()) }) { Text(stringResource(R.string.action_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}

@Composable
private fun ResetDialog(onReset: (Double) -> Unit, onDismiss: () -> Unit) {
    var amount by remember { mutableStateOf("10000") }
    val value = amount.replace(',', '.').trim().toDoubleOrNull()
    val valid = value != null && value in 100.0..10_000_000.0
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.settings_reset)) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(stringResource(R.string.settings_reset_text))
                NumberField(stringResource(R.string.settings_reset_amount), amount, "100 – 10 000 000") { amount = it }
            }
        },
        confirmButton = {
            TextButton(enabled = valid, onClick = { onReset(value!!) }) {
                Text(stringResource(R.string.settings_reset), color = MaterialTheme.colorScheme.error)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}
