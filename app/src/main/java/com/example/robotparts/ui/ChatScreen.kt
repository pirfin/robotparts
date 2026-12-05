package com.example.robotparts.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SuggestionChip
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.example.robotparts.data.ChatMessage
import com.example.robotparts.data.ClientItem
import com.example.robotparts.data.HealthStatus
import com.example.robotparts.data.PartItem
import com.example.robotparts.data.ServerConfig
import com.example.robotparts.ui.theme.StockGreen
import com.example.robotparts.ui.theme.StockGreenContainer
import com.example.robotparts.ui.theme.StockRed
import com.example.robotparts.ui.theme.StockRedContainer
import java.util.Locale

private val QUICK_PROMPTS = listOf(
    "Filtro Cummins ISX",
    "Cámara de freno 30/30",
    "Bolsa de aire Freightliner",
    "Alternador 24V",
    "¿Qué clientes tienen crédito?",
)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ChatScreen(
    state: ChatUiState,
    onInputChanged: (String) -> Unit,
    onSendClick: () -> Unit,
    onQuickPromptClick: (String) -> Unit,
    onMicClick: () -> Unit,
    onToggleVoiceOutput: () -> Unit,
    onStopSpeakingClick: () -> Unit,
    onResetChatClick: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenWarehouse: () -> Unit,
    onOpenClients: () -> Unit,
    onClientCardClick: (ClientItem) -> Unit,
    onCloseSettings: () -> Unit,
    onAutoConnect: () -> Unit,
    onTestConnection: (String) -> Unit,
    onSaveServerUrl: (String) -> Unit,
) {
    val listState = rememberLazyListState()

    LaunchedEffect(state.messages.size, state.isLoading) {
        if (state.messages.isNotEmpty()) {
            listState.animateScrollToItem(state.messages.size - 1)
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                    titleContentColor = MaterialTheme.colorScheme.onSurface,
                ),
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(
                            modifier = Modifier
                                .size(38.dp)
                                .clip(CircleShape)
                                .background(MaterialTheme.colorScheme.primaryContainer),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = "RP",
                                style = MaterialTheme.typography.titleSmall,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                            )
                        }
                        Spacer(modifier = Modifier.width(10.dp))
                        Column {
                            Text(
                                text = "RobotParts Pesados",
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            ConnectionSubtitle(
                                health = state.healthStatus,
                                isTesting = state.isTestingConnection,
                                onClick = onOpenSettings,
                            )
                        }
                    }
                },
                actions = {
                    TextButton(
                        onClick = onOpenClients,
                        contentPadding = PaddingValues(horizontal = 6.dp),
                    ) {
                        Text("Clientes", fontWeight = FontWeight.Bold)
                    }
                    TextButton(
                        onClick = onOpenWarehouse,
                        contentPadding = PaddingValues(horizontal = 6.dp),
                    ) {
                        Text("Almacén", fontWeight = FontWeight.Bold)
                    }
                    IconButton(onClick = onToggleVoiceOutput) {
                        Icon(
                            imageVector = if (state.voiceOutputEnabled) AppIcons.VolumeUp else AppIcons.VolumeOff,
                            contentDescription = if (state.voiceOutputEnabled) "Silenciar voz" else "Activar voz",
                            tint = if (state.voiceOutputEnabled) {
                                MaterialTheme.colorScheme.primary
                            } else {
                                MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        )
                    }
                    IconButton(onClick = onResetChatClick) {
                        Icon(
                            imageVector = AppIcons.Refresh,
                            contentDescription = "Nueva conversación",
                        )
                    }
                    IconButton(onClick = onOpenSettings) {
                        Icon(
                            imageVector = AppIcons.Settings,
                            contentDescription = "Configurar servidor PC",
                        )
                    }
                },
            )
        },
        bottomBar = {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(MaterialTheme.colorScheme.surface)
                    .navigationBarsPadding()
                    .imePadding(),
            ) {
                HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)

                if (state.isListening) {
                    VoiceBanner(
                        text = if (state.partialSpeech.isNotBlank()) {
                            "Escuchando: \"${state.partialSpeech}\""
                        } else {
                            "Escuchando... pregunta por un repuesto de camión"
                        },
                        actionLabel = "Detener",
                        containerColor = MaterialTheme.colorScheme.primaryContainer,
                        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                        onAction = onMicClick,
                    )
                } else if (state.isSpeaking) {
                    VoiceBanner(
                        text = "El empleado IA está hablando...",
                        actionLabel = "Silenciar",
                        containerColor = MaterialTheme.colorScheme.secondaryContainer,
                        contentColor = MaterialTheme.colorScheme.onSecondaryContainer,
                        onAction = onStopSpeakingClick,
                    )
                } else if (!state.voiceNotice.isNullOrBlank()) {
                    VoiceBanner(
                        text = state.voiceNotice,
                        actionLabel = null,
                        containerColor = MaterialTheme.colorScheme.errorContainer,
                        contentColor = MaterialTheme.colorScheme.onErrorContainer,
                        onAction = {},
                    )
                }

                InputBar(
                    text = state.inputText,
                    isLoading = state.isLoading,
                    isListening = state.isListening,
                    onTextChanged = onInputChanged,
                    onMicClick = onMicClick,
                    onSendClick = onSendClick,
                )
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(innerPadding),
        ) {
            if (!state.healthStatus.isConnected) {
                Surface(
                    color = MaterialTheme.colorScheme.primaryContainer,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = if (state.isTestingConnection) {
                                "Buscando la PC automáticamente..."
                            } else {
                                "Abre 'RobotParts PC' en la computadora y toca Buscar."
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                            modifier = Modifier.weight(1f),
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Button(
                            onClick = onAutoConnect,
                            enabled = !state.isTestingConnection,
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                        ) {
                            Text(if (state.isTestingConnection) "Buscando..." else "Buscar PC")
                        }
                    }
                }
            }

            LazyColumn(
                state = listState,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(state.messages, key = { it.id }) { msg ->
                    ChatMessageItem(
                        message = msg,
                        onClientCardClick = onClientCardClick,
                    )
                }

                if (state.isLoading) {
                    item(key = "loading") {
                        TypingIndicator()
                    }
                }
            }

            if (state.messages.size <= 1 && !state.isLoading) {
                LazyRow(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 8.dp),
                    contentPadding = PaddingValues(horizontal = 14.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    items(QUICK_PROMPTS) { prompt ->
                        SuggestionChip(
                            onClick = { onQuickPromptClick(prompt) },
                            label = { Text(prompt) },
                        )
                    }
                }
            }
        }
    }

    if (state.showSettingsDialog) {
        ServerSettingsDialog(
            currentUrl = state.serverUrl,
            healthStatus = state.healthStatus,
            isTesting = state.isTestingConnection,
            onDismiss = onCloseSettings,
            onAutoConnect = onAutoConnect,
            onTest = onTestConnection,
            onSave = onSaveServerUrl,
        )
    }
}

@Composable
private fun ConnectionSubtitle(
    health: HealthStatus,
    isTesting: Boolean,
    onClick: () -> Unit,
) {
    val dotColor = when {
        isTesting -> MaterialTheme.colorScheme.secondary
        health.isConnected -> StockGreen
        else -> StockRed
    }
    val label = when {
        isTesting -> "Conectando con PC..."
        health.isConnected && health.ollamaConnected ->
            "En línea · IA ${health.ollamaModel.substringBefore(":")} · ${health.totalParts} piezas"
        health.isConnected ->
            "En línea · Inventario (${health.totalParts} piezas)"
        else -> "Sin conexión (toca para configurar IP)"
    }

    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.clickable(onClick = onClick),
    ) {
        Box(
            modifier = Modifier
                .size(8.dp)
                .clip(CircleShape)
                .background(dotColor),
        )
        Spacer(modifier = Modifier.width(6.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
private fun VoiceBanner(
    text: String,
    actionLabel: String?,
    containerColor: Color,
    contentColor: Color,
    onAction: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(containerColor)
            .padding(horizontal = 14.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.bodySmall,
            color = contentColor,
            modifier = Modifier.weight(1f),
        )
        if (actionLabel != null) {
            TextButton(onClick = onAction) {
                Text(actionLabel, color = contentColor, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun ChatMessageItem(
    message: ChatMessage,
    onClientCardClick: (ClientItem) -> Unit,
) {
    val alignment = if (message.isFromUser) Alignment.End else Alignment.Start
    val bubbleColor = when {
        message.isFromUser -> MaterialTheme.colorScheme.primary
        message.isError -> MaterialTheme.colorScheme.errorContainer
        else -> MaterialTheme.colorScheme.surface
    }
    val textColor = when {
        message.isFromUser -> MaterialTheme.colorScheme.onPrimary
        message.isError -> MaterialTheme.colorScheme.onErrorContainer
        else -> MaterialTheme.colorScheme.onSurface
    }
    val shape = if (message.isFromUser) {
        RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp)
    } else {
        RoundedCornerShape(18.dp, 18.dp, 18.dp, 4.dp)
    }

    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = alignment,
    ) {
        Surface(
            color = bubbleColor,
            shape = shape,
            tonalElevation = if (message.isFromUser) 0.dp else 1.dp,
            shadowElevation = if (message.isFromUser) 0.dp else 1.dp,
            modifier = Modifier.widthIn(max = 310.dp),
        ) {
            Column(modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
                Text(
                    text = message.text,
                    style = MaterialTheme.typography.bodyMedium,
                    color = textColor,
                )
            }
        }

        if (message.clients.isNotEmpty()) {
            Spacer(modifier = Modifier.height(8.dp))
            Column(
                modifier = Modifier.fillMaxWidth(0.95f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                message.clients.forEach { client ->
                    ChatClientCard(
                        client = client,
                        onClick = { onClientCardClick(client) },
                    )
                }
            }
        }

        if (message.parts.isNotEmpty()) {
            Spacer(modifier = Modifier.height(8.dp))
            Column(
                modifier = Modifier.fillMaxWidth(0.95f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                message.parts.forEach { part ->
                    PartCard(part = part)
                }
            }
        }
    }
}

@Composable
private fun ChatClientCard(
    client: ClientItem,
    onClick: () -> Unit,
) {
    val badgeBg = if (client.hasCredit) StockGreenContainer else Color.Gray.copy(alpha = 0.16f)
    val badgeFg = if (client.hasCredit) StockGreen else MaterialTheme.colorScheme.onSurfaceVariant
    val accentBg = Color(0xFF7C3AED)

    Card(
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Surface(
                    shape = RoundedCornerShape(6.dp),
                    color = accentBg,
                ) {
                    Text(
                        text = "CLIENTE",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = Color.White,
                        modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp),
                    )
                }
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = badgeBg,
                ) {
                    Text(
                        text = if (client.hasCredit) "CRÉDITO: SÍ" else "CONTADO",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = badgeFg,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp),
                    )
                }
            }

            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = client.name.ifBlank { "Sin nombre" },
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
                color = MaterialTheme.colorScheme.onSurface,
            )

            Spacer(modifier = Modifier.height(4.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = "Deuda: $${String.format(Locale.US, "%.2f", client.balance)}",
                    style = MaterialTheme.typography.bodySmall,
                    fontWeight = FontWeight.Bold,
                    color = if (client.balance > 0.0) StockRed else StockGreen,
                )
                if (client.creditLimit > 0.0) {
                    Text(
                        text = "Límite: $${String.format(Locale.US, "%.2f", client.creditLimit)}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
                if (client.creditDays > 0) {
                    Text(
                        text = "${client.creditDays} días",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            if (client.balance > 0.0) {
                val dateLabel = client.balanceUpdatedAt.ifBlank { "Saldo inicial Valery" }
                Text(
                    text = "Fecha deuda: $dateLabel",
                    style = MaterialTheme.typography.labelSmall,
                    color = StockRed,
                )
            }

            val meta = buildList {
                if (client.rif.isNotBlank()) add("RIF/CI: ${client.rif}")
                if (client.phone.isNotBlank()) add("Tel: ${client.phone}")
            }
            if (meta.isNotEmpty()) {
                Spacer(modifier = Modifier.height(3.dp))
                Text(
                    text = meta.joinToString(" · "),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (client.address.isNotBlank()) {
                Text(
                    text = client.address,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "Toca para ver sus notas y sumar a deuda →",
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.SemiBold,
                color = accentBg,
            )
        }
    }
}

@Composable
private fun PartCard(part: PartItem) {
    val isSup = part.isSupplier
    val inStock = part.stock > 0
    val stockBg = when {
        isSup -> MaterialTheme.colorScheme.secondaryContainer
        inStock -> StockGreenContainer
        else -> StockRedContainer
    }
    val stockFg = when {
        isSup -> MaterialTheme.colorScheme.onSecondaryContainer
        inStock -> StockGreen
        else -> StockRed
    }
    val priceFormatted = if (part.price > 0.0) {
        String.format(Locale.US, "$%.2f", part.price)
    } else {
        "Consultar"
    }

    Card(
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Top,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = part.name,
                        style = MaterialTheme.typography.titleSmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = if (isSup) {
                            val sup = part.supplierName.ifBlank { part.brand }
                            "Proveedor: $sup" + if (part.brand.isNotBlank() && part.brand != sup) " · ${part.brand}" else ""
                        } else {
                            "${part.brand} · ${part.category}"
                        },
                        style = MaterialTheme.typography.labelMedium,
                        color = if (isSup) MaterialTheme.colorScheme.secondary else MaterialTheme.colorScheme.primary,
                    )
                }
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = priceFormatted,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.ExtraBold,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }

            Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Surface(
                    color = stockBg,
                    shape = RoundedCornerShape(8.dp),
                ) {
                    Text(
                        text = when {
                            isSup && part.supplierExist.isNotBlank() -> "Por encargo · Disp: ${part.supplierExist}"
                            isSup -> "Proveedor · Por encargo"
                            inStock -> "En stock: ${part.stock}"
                            else -> "Agotado"
                        },
                        color = stockFg,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                }
                if (isSup && part.contact.isNotBlank()) {
                    Text(
                        text = "Tel: ${part.contact}",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else if (part.shelf.isNotBlank() || part.shelfCode.isNotBlank()) {
                    Text(
                        text = buildString {
                            append(if (part.shelf.isNotBlank()) "Estantería ${part.shelf}" else "Estantería por asignar")
                            if (part.shelfCode.isNotBlank()) append(" · Cód. estante ${part.shelfCode}")
                        },
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                } else if (part.location.isNotBlank()) {
                    Text(
                        text = part.location,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            Spacer(modifier = Modifier.height(6.dp))

            Text(
                text = if (isSup) {
                    if (part.sku.isNotBlank() && part.sku != "PROVEEDOR") "Código proveedor: ${part.sku}" else part.description
                } else {
                    "Código Valery: ${part.sku}" + if (part.oemRef.isNotBlank()) " · Ref: ${part.oemRef}" else ""
                },
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (!isSup && part.compatibleModels.isNotBlank()) {
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "Aplica a: ${part.compatibleModels}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun TypingIndicator() {
    Surface(
        color = MaterialTheme.colorScheme.surface,
        shape = RoundedCornerShape(16.dp),
        tonalElevation = 1.dp,
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            CircularProgressIndicator(
                modifier = Modifier.size(16.dp),
                strokeWidth = 2.dp,
            )
            Spacer(modifier = Modifier.width(10.dp))
            Text(
                text = "Consultando inventario pesado...",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

@Composable
private fun InputBar(
    text: String,
    isLoading: Boolean,
    isListening: Boolean,
    onTextChanged: (String) -> Unit,
    onMicClick: () -> Unit,
    onSendClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        OutlinedTextField(
            value = text,
            onValueChange = onTextChanged,
            modifier = Modifier.weight(1f),
            placeholder = { Text("Pregunta por una pieza o código OEM...") },
            shape = RoundedCornerShape(24.dp),
            maxLines = 3,
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
            keyboardActions = KeyboardActions(onSend = { onSendClick() }),
        )

        Spacer(modifier = Modifier.width(6.dp))

        FilledIconButton(
            onClick = onMicClick,
            colors = IconButtonDefaults.filledIconButtonColors(
                containerColor = if (isListening) StockRed else MaterialTheme.colorScheme.secondaryContainer,
                contentColor = if (isListening) Color.White else MaterialTheme.colorScheme.onSecondaryContainer,
            ),
            modifier = Modifier.size(48.dp),
        ) {
            Icon(
                imageVector = if (isListening) AppIcons.Stop else AppIcons.Mic,
                contentDescription = if (isListening) "Detener dictado" else "Hablar por micrófono",
            )
        }

        Spacer(modifier = Modifier.width(6.dp))

        FilledIconButton(
            onClick = onSendClick,
            enabled = text.isNotBlank() && !isLoading,
            modifier = Modifier.size(48.dp),
        ) {
            Icon(
                imageVector = AppIcons.Send,
                contentDescription = "Enviar mensaje",
            )
        }
    }
}

@Composable
private fun ServerSettingsDialog(
    currentUrl: String,
    healthStatus: HealthStatus,
    isTesting: Boolean,
    onDismiss: () -> Unit,
    onAutoConnect: () -> Unit,
    onTest: (String) -> Unit,
    onSave: (String) -> Unit,
) {
    var draftUrl by remember(currentUrl) { mutableStateOf(currentUrl) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Conexión con la PC") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = onAutoConnect,
                    enabled = !isTesting,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    if (isTesting) {
                        CircularProgressIndicator(
                            modifier = Modifier.size(16.dp),
                            strokeWidth = 2.dp,
                            color = MaterialTheme.colorScheme.onPrimary,
                        )
                        Spacer(modifier = Modifier.width(8.dp))
                        Text("Buscando PC...")
                    } else {
                        Text("Buscar PC automáticamente")
                    }
                }

                HorizontalDivider()

                Text(
                    text = "Opciones avanzadas (solo si necesitas ingresar la dirección manual):",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )

                OutlinedTextField(
                    value = draftUrl,
                    onValueChange = { draftUrl = it },
                    label = { Text("URL manual") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )

                OutlinedButton(
                    onClick = { onTest(draftUrl) },
                    enabled = !isTesting,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Probar URL manual")
                }

                val statusText = when {
                    healthStatus.isConnected ->
                        "Conectado a ${healthStatus.storeName} (${healthStatus.totalParts} piezas). " +
                            if (healthStatus.ollamaConnected) "Ollama activo: ${healthStatus.ollamaModel}"
                            else "Modo respaldo SQLite (Ollama apagado)."
                    !healthStatus.errorMessage.isNullOrBlank() -> healthStatus.errorMessage
                    else -> "Aún no se ha verificado la conexión."
                }
                Text(
                    text = statusText,
                    style = MaterialTheme.typography.labelSmall,
                    color = if (healthStatus.isConnected) StockGreen else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        },
        confirmButton = {
            Button(onClick = { onSave(draftUrl) }) {
                Text("Guardar")
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Cancelar")
            }
        },
    )
}
