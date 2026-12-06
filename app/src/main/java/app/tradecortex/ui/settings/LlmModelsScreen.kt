package app.tradecortex.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.InputChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import app.tradecortex.AppContainer
import app.tradecortex.R
import app.tradecortex.data.LlmModel
import app.tradecortex.data.LlmModelIn
import app.tradecortex.data.LlmModelUpdate
import app.tradecortex.data.LlmStatus
import app.tradecortex.ui.common.ConfirmDialog
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Labels
import app.tradecortex.ui.common.Load
import app.tradecortex.ui.common.LoadContent
import app.tradecortex.ui.common.Screen
import app.tradecortex.ui.common.SectionCard
import app.tradecortex.ui.common.ValueRow
import app.tradecortex.ui.common.appContainer
import app.tradecortex.ui.common.appViewModel
import app.tradecortex.ui.common.attempt
import app.tradecortex.ui.common.errorText
import app.tradecortex.ui.common.openUrl
import app.tradecortex.ui.common.toLoad
import app.tradecortex.ui.common.toast
import app.tradecortex.ui.theme.PnlColors
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

data class LlmData(val models: List<LlmModel>, val status: LlmStatus?)

/** The user's own models, or (admin) the system models; the same chips and editor for both. */
class LlmViewModel(private val container: AppContainer, private val admin: Boolean) : ViewModel() {
    val state = MutableStateFlow<Load<LlmData>>(Load.Loading)
    val busy = MutableStateFlow(false)

    fun load() {
        viewModelScope.launch {
            state.value = attempt {
                coroutineScope {
                    val status = async { if (admin) null else runCatching { container.llm.status() }.getOrNull() }
                    LlmData(container.llm.models(admin), status.await())
                }
            }.toLoad()
        }
    }

    private fun act(onError: (Throwable) -> Unit, onDone: () -> Unit = {}, block: suspend () -> Unit) {
        viewModelScope.launch {
            busy.value = true
            attempt { block() }.onSuccess { onDone() }.onFailure(onError)
            busy.value = false
            load()
        }
    }

    fun create(model: LlmModelIn, onDone: () -> Unit, onError: (Throwable) -> Unit) =
        act(onError, onDone) { container.llm.create(admin, model) }

    fun update(id: Long, update: LlmModelUpdate, onDone: () -> Unit, onError: (Throwable) -> Unit) =
        act(onError, onDone) { container.llm.update(admin, id, update) }

    fun delete(id: Long, onError: (Throwable) -> Unit) = act(onError) { container.llm.delete(admin, id) }

    fun move(models: List<LlmModel>, id: Long, by: Int, onError: (Throwable) -> Unit) {
        val ids = models.map { it.id }.toMutableList()
        val from = ids.indexOf(id)
        val to = (from + by).coerceIn(0, ids.lastIndex)
        if (from < 0 || from == to) return
        ids.add(to, ids.removeAt(from))
        act(onError) { container.llm.order(admin, ids) }
    }

    fun setUseSystem(value: Boolean, onError: (Throwable) -> Unit) = act(onError) { container.auth.setUseSystemLlm(value) }
}

@Composable
fun LlmModelsScreen(onBack: () -> Unit) {
    Screen(title = stringResource(R.string.llm_title), onBack = onBack) { padding ->
        LlmModelsContent(admin = false, modifier = Modifier.padding(padding))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun LlmModelsContent(admin: Boolean, modifier: Modifier = Modifier) {
    val vm = appViewModel(key = "llm-$admin") { c, _ -> LlmViewModel(c, admin) }
    val context = LocalContext.current
    LaunchedEffect(Unit) { vm.load() }
    val state by vm.state.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    val me by appContainer().auth.me.collectAsStateWithLifecycle()
    var editing by remember { mutableStateOf<LlmModel?>(null) }
    var adding by remember { mutableStateOf(false) }
    var details by remember { mutableStateOf<LlmModel?>(null) }
    var deleting by remember { mutableStateOf<LlmModel?>(null) }
    val onError: (Throwable) -> Unit = { toast(context, errorText(context, it)) }

    LoadContent(state, onRetry = vm::load, modifier = modifier) { data ->
        Column(
            modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                stringResource(if (admin) R.string.llm_admin_intro else R.string.llm_intro),
                style = MaterialTheme.typography.bodyMedium,
            )
            data.status?.let { status ->
                SectionCard(title = stringResource(R.string.llm_status)) {
                    Text(
                        status.activeModel?.let { stringResource(R.string.agent_model, it) } ?: stringResource(R.string.llm_none_available),
                        style = MaterialTheme.typography.bodyLarge,
                        color = if (status.activeModel == null) MaterialTheme.colorScheme.error else Color.Unspecified,
                    )
                    Spacer(Modifier.height(4.dp))
                    SwitchRow(
                        stringResource(R.string.llm_use_system),
                        stringResource(R.string.llm_use_system_desc, status.systemDecisionsUsed, status.systemDecisionLimit),
                        me?.useSystemLlm ?: status.useSystemLlm,
                        !busy,
                    ) { vm.setUseSystem(it, onError) }
                }
            }
            SectionCard(title = stringResource(if (admin) R.string.llm_system_models else R.string.llm_my_models)) {
                if (data.models.isEmpty()) {
                    Text(
                        stringResource(if (admin) R.string.llm_admin_empty else R.string.llm_empty),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else {
                    Text(stringResource(R.string.llm_order_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        data.models.forEachIndexed { i, m ->
                            InputChip(
                                selected = m.enabled,
                                onClick = { details = m },
                                label = { Text("${i + 1}. ${m.display}" + if (admin) " · " + stringResource(Labels.role(m.role)) else "") },
                                leadingIcon = { StatusDot(m.status) },
                            )
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                Button(onClick = { adding = true }, enabled = !busy) {
                    Icon(Icons.Filled.Add, contentDescription = null)
                    Spacer(Modifier.width(6.dp))
                    Text(stringResource(R.string.llm_add))
                }
            }
            if (!admin) {
                TextButton(onClick = { openUrl(context, "https://aistudio.google.com/apikey") }) {
                    Text(stringResource(R.string.llm_get_gemini_key))
                }
                Text(stringResource(R.string.llm_key_note), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }

        details?.let { m ->
            val index = data.models.indexOfFirst { it.id == m.id }
            ModelDetailsDialog(
                model = m,
                admin = admin,
                canMoveUp = index > 0,
                canMoveDown = index in 0 until data.models.lastIndex,
                onMove = { by -> details = null; vm.move(data.models, m.id, by, onError) },
                onToggle = { details = null; vm.update(m.id, LlmModelUpdate(enabled = !m.enabled), {}, onError) },
                onEdit = { details = null; editing = m },
                onDelete = { details = null; deleting = m },
                onDismiss = { details = null },
            )
        }
        if (adding || editing != null) {
            ModelEditorDialog(
                existing = editing,
                admin = admin,
                busy = busy,
                onSave = { create, update ->
                    val close = { adding = false; editing = null }
                    if (create != null) vm.create(create, close, onError)
                    else if (update != null) editing?.let { vm.update(it.id, update, close, onError) }
                },
                onDismiss = { adding = false; editing = null },
            )
        }
        deleting?.let { m ->
            ConfirmDialog(
                title = stringResource(R.string.llm_delete_title),
                text = stringResource(R.string.llm_delete_text, m.display),
                confirm = stringResource(R.string.action_delete),
                destructive = true,
                onConfirm = { deleting = null; vm.delete(m.id, onError) },
                onDismiss = { deleting = null },
            )
        }
    }
}

@Composable
private fun statusColor(status: String): Color = when (status) {
    "available" -> PnlColors.profit
    "cooldown", "exhausted" -> MaterialTheme.colorScheme.tertiary
    "invalid" -> PnlColors.loss
    else -> MaterialTheme.colorScheme.outline
}

@Composable
private fun StatusDot(status: String) {
    Box(Modifier.size(10.dp).clip(CircleShape).background(statusColor(status)))
}

@Composable
private fun ModelDetailsDialog(
    model: LlmModel,
    admin: Boolean,
    canMoveUp: Boolean,
    canMoveDown: Boolean,
    onMove: (Int) -> Unit,
    onToggle: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(model.display) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    StatusDot(model.status)
                    Spacer(Modifier.width(8.dp))
                    Text(stringResource(Labels.modelStatus(model.status)), fontWeight = FontWeight.SemiBold, color = statusColor(model.status))
                }
                model.availableAt?.takeIf { model.status == "cooldown" || model.status == "exhausted" }?.let {
                    Text(stringResource(R.string.model_available_at, Format.dateTime(it)), style = MaterialTheme.typography.bodySmall)
                }
                model.invalidReason?.let { Text(stringResource(R.string.model_invalid_reason, it), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error) }
                Spacer(Modifier.height(8.dp))
                ValueRow(stringResource(R.string.model_provider), stringResource(if (model.provider == "gemini") R.string.provider_gemini else R.string.provider_openai))
                ValueRow(stringResource(R.string.model_name), model.model)
                model.baseUrl?.let { ValueRow(stringResource(R.string.model_base_url), it) }
                ValueRow(stringResource(R.string.model_key), model.keyHint)
                if (admin) ValueRow(stringResource(R.string.model_role), stringResource(Labels.role(model.role)))
                ValueRow(stringResource(R.string.model_calls_today), "${model.callsToday} / ${model.errorsToday}")
                model.lastUsedAt?.let { ValueRow(stringResource(R.string.model_last_used), Format.relative(it)) }
                model.lastError?.let {
                    Spacer(Modifier.height(4.dp))
                    Text(stringResource(R.string.model_last_error, it), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.model_order), Modifier.weight(1f))
                    IconButton(onClick = { onMove(-1) }, enabled = canMoveUp) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, stringResource(R.string.model_move_earlier))
                    }
                    IconButton(onClick = { onMove(1) }, enabled = canMoveDown) {
                        Icon(Icons.AutoMirrored.Filled.ArrowForward, stringResource(R.string.model_move_later))
                    }
                }
                Row {
                    TextButton(onClick = onToggle) { Text(stringResource(if (model.enabled) R.string.model_turn_off else R.string.model_turn_on)) }
                    TextButton(onClick = onEdit) { Text(stringResource(R.string.action_edit)) }
                    TextButton(onClick = onDelete) { Text(stringResource(R.string.action_delete), color = MaterialTheme.colorScheme.error) }
                }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_close)) } },
    )
}

private val openAiPresets = listOf(
    "OpenAI" to "https://api.openai.com/v1",
    "OpenRouter" to "https://openrouter.ai/api/v1",
    "Groq" to "https://api.groq.com/openai/v1",
    "DeepSeek" to "https://api.deepseek.com/v1",
    "Mistral" to "https://api.mistral.ai/v1",
)

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
private fun ModelEditorDialog(
    existing: LlmModel?,
    admin: Boolean,
    busy: Boolean,
    onSave: (LlmModelIn?, LlmModelUpdate?) -> Unit,
    onDismiss: () -> Unit,
) {
    var provider by remember { mutableStateOf(existing?.provider ?: "gemini") }
    var model by remember { mutableStateOf(existing?.model ?: "") }
    var apiKey by remember { mutableStateOf("") }
    var baseUrl by remember { mutableStateOf(existing?.baseUrl ?: "") }
    var label by remember { mutableStateOf(existing?.label ?: "") }
    var role by remember { mutableStateOf(existing?.role ?: "both") }
    val needsUrl = provider == "openai"
    val valid = model.isNotBlank() && (existing != null || apiKey.trim().length >= 8) &&
        (!needsUrl || baseUrl.trim().startsWith("https://")) && (apiKey.isEmpty() || apiKey.trim().length >= 8)

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(if (existing == null) R.string.llm_add else R.string.llm_edit)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (existing == null) {
                    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                        listOf("gemini" to R.string.provider_gemini, "openai" to R.string.provider_openai).forEachIndexed { i, (id, res) ->
                            SegmentedButton(
                                selected = provider == id,
                                onClick = { provider = id },
                                shape = SegmentedButtonDefaults.itemShape(i, 2),
                            ) { Text(stringResource(res), maxLines = 1) }
                        }
                    }
                }
                OutlinedTextField(
                    model, { model = it },
                    label = { Text(stringResource(R.string.model_name)) },
                    placeholder = { Text(if (provider == "gemini") "gemini-2.5-flash" else "gpt-4o-mini") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    apiKey, { apiKey = it },
                    label = { Text(stringResource(R.string.model_key)) },
                    supportingText = existing?.let { { Text(stringResource(R.string.model_key_keep, it.keyHint)) } },
                    singleLine = true,
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (needsUrl) {
                    OutlinedTextField(
                        baseUrl, { baseUrl = it },
                        label = { Text(stringResource(R.string.model_base_url)) },
                        placeholder = { Text("https://…/v1") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        openAiPresets.forEach { (name, url) ->
                            AssistChip(onClick = { baseUrl = url }, label = { Text(name) })
                        }
                    }
                }
                OutlinedTextField(
                    label, { if (it.length <= 40) label = it },
                    label = { Text(stringResource(R.string.model_label)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (admin) {
                    Text(stringResource(R.string.model_role), style = MaterialTheme.typography.bodyMedium)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("analysis", "decision", "both").forEach { r ->
                            FilterChip(selected = role == r, onClick = { role = r }, label = { Text(stringResource(Labels.role(r))) })
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(enabled = valid && !busy, onClick = {
                val key = apiKey.trim()
                if (existing == null) {
                    onSave(
                        LlmModelIn(
                            provider = provider,
                            model = model.trim(),
                            apiKey = key,
                            baseUrl = baseUrl.trim().takeIf { needsUrl },
                            label = label.trim(),
                            role = role.takeIf { admin },
                        ),
                        null,
                    )
                } else {
                    onSave(
                        null,
                        LlmModelUpdate(
                            model = model.trim().takeIf { it != existing.model },
                            apiKey = key.ifEmpty { null },
                            baseUrl = baseUrl.trim().takeIf { needsUrl && it != existing.baseUrl },
                            label = label.trim().takeIf { it != (existing.label ?: "") },
                            role = role.takeIf { admin && it != existing.role },
                        ),
                    )
                }
            }) { Text(stringResource(R.string.action_save)) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(stringResource(R.string.action_cancel)) } },
    )
}
