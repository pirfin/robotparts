package com.example.robotparts.ui

import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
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
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.example.robotparts.data.ClientItem
import com.example.robotparts.data.ClientNoteItem
import com.example.robotparts.data.CreditNoteDraftItem
import com.example.robotparts.data.PartItem
import com.example.robotparts.data.RobotApiClient
import com.example.robotparts.ui.theme.StockGreen
import com.example.robotparts.ui.theme.StockRed
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ClientsScreen(
    serverUrl: String,
    onBack: () -> Unit,
    initialClient: ClientItem? = null,
) {
    val scope = rememberCoroutineScope()
    val api = remember { RobotApiClient() }

    var query by remember { mutableStateOf("") }
    var filterMode by remember { mutableStateOf("all") } // "all", "credit", "no_credit", "debt", "no_debt"
    var searchField by remember { mutableStateOf("all") } // "all", "name", "rif", "phone", "address"
    var sortBy by remember { mutableStateOf("default") } // "default", "name", "debt_date", "limit"
    var clients by remember { mutableStateOf<List<ClientItem>>(emptyList()) }
    var totalClients by remember { mutableStateOf(0) }
    var creditClients by remember { mutableStateOf(0) }
    var loading by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var activeNotesClient by remember { mutableStateOf<ClientItem?>(initialClient) }
    var showNewClient by remember { mutableStateOf(false) }

    fun fetchClients(
        searchQuery: String = query,
        mode: String = filterMode,
        field: String = searchField,
        sort: String = sortBy,
    ) {
        loading = true
        errorMessage = null
        scope.launch {
            api.searchClients(
                baseUrl = serverUrl,
                query = searchQuery.trim().ifEmpty { null },
                creditFilter = mode,
                field = field,
                sort = sort,
            ).fold(
                onSuccess = { res ->
                    totalClients = res.totalClients
                    creditClients = res.creditClients
                    clients = res.clients
                    if (res.totalClients == 0) {
                        errorMessage = "Aún no hay clientes cargados en la PC. Impórtalos desde Valery (.gdk) o crea uno nuevo con «+ Nuevo»."
                    } else if (res.clients.isEmpty()) {
                        errorMessage = "No se encontraron clientes con ese filtro/búsqueda."
                    }
                },
                onFailure = {
                    errorMessage = "No hay conexión con la PC."
                },
            )
            loading = false
        }
    }

    LaunchedEffect(query, filterMode, searchField, sortBy) {
        if (query.isNotBlank()) delay(250)
        fetchClients()
    }

    if (showNewClient) {
        BackHandler { showNewClient = false }
        NewClientScreen(
            serverUrl = serverUrl,
            api = api,
            onCreated = { created ->
                showNewClient = false
                query = created.name
                filterMode = "all"
                fetchClients(searchQuery = created.name, mode = "all")
            },
            onBack = { showNewClient = false },
        )
        return
    }

    activeNotesClient?.let { selectedClient ->
        val closeNotes: () -> Unit = {
            if (initialClient != null) {
                onBack()
            } else {
                activeNotesClient = null
            }
        }
        BackHandler { closeNotes() }
        ClientNotesScreen(
            serverUrl = serverUrl,
            initialClient = selectedClient,
            api = api,
            onClientUpdated = { updated ->
                activeNotesClient = updated
                clients = clients.map { if (it.code == updated.code) updated else it }
            },
            onBack = closeNotes,
        )
        return
    }

    Scaffold(
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
                title = {
                    Column {
                        Text("Clientes y Crédito", fontWeight = FontWeight.Bold)
                        if (totalClients > 0) {
                            Text(
                                "$totalClients clientes · $creditClients con crédito",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                },
                navigationIcon = {
                    TextButton(onClick = onBack) { Text("Volver") }
                },
                actions = {
                    TextButton(onClick = { showNewClient = true }) {
                        Text("+ Nuevo", fontWeight = FontWeight.Bold)
                    }
                },
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(innerPadding)
                .navigationBarsPadding()
                .imePadding()
                .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    label = { Text("Buscar por nombre, RIF, tel. o dir.") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { fetchClients() }),
                    modifier = Modifier.weight(1f),
                )
                if (query.isNotBlank() || filterMode != "all" || searchField != "all" || sortBy != "default") {
                    Spacer(Modifier.width(6.dp))
                    TextButton(
                        onClick = {
                            query = ""
                            filterMode = "all"
                            searchField = "all"
                            sortBy = "default"
                        },
                        contentPadding = PaddingValues(horizontal = 6.dp),
                    ) {
                        Text("Limpiar")
                    }
                }
            }

            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val statusOptions = listOf(
                    "all" to "Todos",
                    "credit" to "Con crédito",
                    "no_credit" to "Sin crédito",
                    "debt" to "Con deuda",
                    "no_debt" to "Sin deuda",
                )
                items(statusOptions) { (key, label) ->
                    FilterChip(
                        selected = filterMode == key,
                        onClick = { filterMode = key },
                        label = { Text(label) },
                    )
                }
            }

            LazyRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                item {
                    val fieldLabels = mapOf(
                        "all" to "En: Todos",
                        "name" to "En: Nombre",
                        "rif" to "En: Cédula/RIF",
                        "phone" to "En: Teléfono",
                        "address" to "En: Dirección",
                    )
                    val fieldOrder = listOf("all", "name", "rif", "phone", "address")
                    FilterChip(
                        selected = searchField != "all",
                        onClick = {
                            val nextIdx = (fieldOrder.indexOf(searchField) + 1) % fieldOrder.size
                            searchField = fieldOrder[nextIdx]
                        },
                        label = { Text(fieldLabels[searchField] ?: "En: Todos") },
                    )
                }
                item {
                    val sortLabels = mapOf(
                        "default" to "Orden: Mayor deuda",
                        "name" to "Orden: Nombre A-Z",
                        "debt_date" to "Orden: Fecha deuda",
                        "limit" to "Orden: Mayor límite",
                    )
                    val sortOrder = listOf("default", "name", "debt_date", "limit")
                    FilterChip(
                        selected = sortBy != "default",
                        onClick = {
                            val nextIdx = (sortOrder.indexOf(sortBy) + 1) % sortOrder.size
                            sortBy = sortOrder[nextIdx]
                        },
                        label = { Text(sortLabels[sortBy] ?: "Orden: Mayor deuda") },
                    )
                }
            }

            if (loading) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 24.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    CircularProgressIndicator()
                }
            } else if (errorMessage != null) {
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        text = errorMessage ?: "",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(14.dp),
                    )
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    contentPadding = PaddingValues(bottom = 16.dp),
                ) {
                    items(clients, key = { it.code.ifBlank { it.name } }) { client ->
                        ClientCard(
                            client = client,
                            onClick = { activeNotesClient = client },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun ClientCard(
    client: ClientItem,
    onClick: () -> Unit,
) {
    val badgeBg = if (client.hasCredit) StockGreen.copy(alpha = 0.16f) else Color.Gray.copy(alpha = 0.16f)
    val badgeFg = if (client.hasCredit) StockGreen else MaterialTheme.colorScheme.onSurfaceVariant

    Card(
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.Top,
            ) {
                Text(
                    text = client.name.ifBlank { "Sin nombre" },
                    style = MaterialTheme.typography.bodyLarge,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.weight(1f).padding(end = 8.dp),
                )
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = badgeBg,
                ) {
                    Text(
                        text = if (client.hasCredit) "CRÉDITO: SÍ" else "CONTADO",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = badgeFg,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                }
            }

            if (client.hasCredit || client.balance > 0.0 || client.creditLimit > 0.0) {
                Spacer(Modifier.height(6.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    if (client.creditLimit > 0.0) {
                        Text(
                            text = "Límite: $${String.format(Locale.US, "%.2f", client.creditLimit)}",
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                    if (client.creditDays > 0) {
                        Text(
                            text = "Plazo: ${client.creditDays} días",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                    }
                    Text(
                        text = "Debe: $${String.format(Locale.US, "%.2f", client.balance)}",
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.Bold,
                        color = if (client.balance > 0.0) StockRed else StockGreen,
                    )
                }
                if (client.balance > 0.0) {
                    val dateLabel = client.balanceUpdatedAt.ifBlank { "Saldo inicial Valery" }
                    Text(
                        text = "Fecha deuda: $dateLabel",
                        style = MaterialTheme.typography.labelSmall,
                        color = StockRed,
                    )
                }
            }

            Spacer(Modifier.height(4.dp))
            val metaParts = buildList {
                if (client.rif.isNotBlank()) add("RIF/CI: ${client.rif}")
                if (client.code.isNotBlank()) add("Cód: ${client.code}")
                if (client.phone.isNotBlank()) add("Tel: ${client.phone}")
            }
            if (metaParts.isNotEmpty()) {
                Text(
                    text = metaParts.joinToString(" · "),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Text(
                text = "Toca para ver todas sus notas y deuda →",
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier.padding(top = 4.dp),
            )
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun NewClientScreen(
    serverUrl: String,
    api: RobotApiClient,
    onCreated: (ClientItem) -> Unit,
    onBack: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var name by remember { mutableStateOf("") }
    var rif by remember { mutableStateOf("") }
    var phone by remember { mutableStateOf("") }
    var address by remember { mutableStateOf("") }
    var hasCredit by remember { mutableStateOf(true) }
    var limitText by remember { mutableStateOf("") }
    var daysText by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    var errorMsg by remember { mutableStateOf<String?>(null) }

    fun save() {
        val cleanName = name.trim()
        if (cleanName.length < 2) {
            errorMsg = "Escribe el nombre del cliente."
            return
        }
        val limit = limitText.trim().replace(",", ".").toDoubleOrNull() ?: 0.0
        val days = daysText.trim().toIntOrNull() ?: 0
        loading = true
        errorMsg = null
        scope.launch {
            api.createClient(
                baseUrl = serverUrl,
                name = cleanName,
                rif = rif.trim(),
                phone = phone.trim(),
                address = address.trim(),
                hasCredit = hasCredit,
                creditLimit = limit.coerceAtLeast(0.0),
                creditDays = days.coerceAtLeast(0),
            ).fold(
                onSuccess = { created -> onCreated(created) },
                onFailure = { err ->
                    errorMsg = err.localizedMessage ?: "No se pudo guardar el cliente."
                    loading = false
                },
            )
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
                title = { Text("Nuevo cliente", fontWeight = FontWeight.Bold) },
                navigationIcon = {
                    TextButton(onClick = onBack) { Text("Volver") }
                },
            )
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(innerPadding)
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Nombre o razón social *") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = rif,
                onValueChange = { rif = it },
                label = { Text("Cédula o RIF") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = phone,
                onValueChange = { phone = it },
                label = { Text("Teléfono") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = address,
                onValueChange = { address = it },
                label = { Text("Dirección") },
                maxLines = 3,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { hasCredit = !hasCredit },
            ) {
                Checkbox(checked = hasCredit, onCheckedChange = { hasCredit = it })
                Text("Tiene crédito autorizado", fontWeight = FontWeight.SemiBold)
            }
            if (hasCredit) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = limitText,
                        onValueChange = { limitText = it },
                        label = { Text("Límite ($ opcional)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.weight(1f),
                    )
                    OutlinedTextField(
                        value = daysText,
                        onValueChange = { daysText = it.filter { c -> c.isDigit() } },
                        label = { Text("Días (opcional)") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.weight(1f),
                    )
                }
            }

            errorMsg?.let { msg ->
                Text(msg, color = StockRed, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold)
            }

            Button(
                onClick = { save() },
                enabled = !loading,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(if (loading) "Guardando..." else "Guardar cliente", fontWeight = FontWeight.Bold)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ClientNotesScreen(
    serverUrl: String,
    initialClient: ClientItem,
    api: RobotApiClient,
    onClientUpdated: (ClientItem) -> Unit,
    onBack: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var client by remember { mutableStateOf(initialClient) }
    var notes by remember { mutableStateOf<List<ClientNoteItem>>(emptyList()) }
    var noteType by remember { mutableStateOf("charge") } // "charge" or "payment"

    // Charge (parts) state
    var partQuery by remember { mutableStateOf("") }
    var partResults by remember { mutableStateOf<List<PartItem>>(emptyList()) }
    var selectedPart by remember { mutableStateOf<PartItem?>(null) }
    var qtyText by remember { mutableStateOf("1") }
    var unitPriceText by remember { mutableStateOf("") } // always empty so user types custom price
    var draftItems by remember { mutableStateOf<List<CreditNoteDraftItem>>(emptyList()) }
    var searchingParts by remember { mutableStateOf(false) }

    // Payment state
    var payAmountText by remember { mutableStateOf("") }
    var payDescText by remember { mutableStateOf("") }

    var loading by remember { mutableStateOf(false) }
    var statusMsg by remember { mutableStateOf<String?>(null) }
    var statusIsError by remember { mutableStateOf(false) }

    fun loadNotes() {
        loading = true
        scope.launch {
            api.getClientNotes(serverUrl, client.code).fold(
                onSuccess = { res ->
                    client = res.client
                    notes = res.notes
                    onClientUpdated(res.client)
                },
                onFailure = {
                    statusMsg = "No se pudo cargar el historial."
                    statusIsError = true
                },
            )
            loading = false
        }
    }

    LaunchedEffect(initialClient.code) {
        loadNotes()
    }

    fun searchParts() {
        val q = partQuery.trim()
        if (q.isEmpty() || searchingParts) return
        searchingParts = true
        statusMsg = null
        scope.launch {
            api.searchParts(serverUrl, q).fold(
                onSuccess = {
                    partResults = it.take(8)
                    if (it.isEmpty()) {
                        statusMsg = "No encontré piezas con \"$q\"."
                        statusIsError = true
                    }
                },
                onFailure = {
                    statusMsg = "No hay conexión con la PC."
                    statusIsError = true
                },
            )
            searchingParts = false
        }
    }

    fun addDraftItem(): Boolean {
        val part = selectedPart
        if (part == null) {
            statusMsg = "Primero busca y selecciona una pieza."
            statusIsError = true
            return false
        }
        val qty = qtyText.trim().toIntOrNull()
        if (qty == null || qty < 1) {
            statusMsg = "La cantidad debe ser un número entero mayor o igual a 1."
            statusIsError = true
            return false
        }
        val price = unitPriceText.trim().replace(",", ".").toDoubleOrNull()
        if (price == null || price <= 0.0) {
            statusMsg = "Escribe el precio unitario de la pieza (mayor a 0)."
            statusIsError = true
            return false
        }
        draftItems = draftItems + CreditNoteDraftItem(
            sku = part.sku,
            name = part.name,
            qty = qty,
            unitPrice = price,
        )
        selectedPart = null
        partResults = emptyList()
        partQuery = ""
        qtyText = "1"
        unitPriceText = ""
        statusMsg = null
        return true
    }

    fun submitNote() {
        if (noteType == "charge") {
            if (!client.hasCredit) {
                statusMsg = "Este cliente no tiene crédito habilitado."
                statusIsError = true
                return
            }
            var itemsToSend = draftItems
            if (selectedPart != null && unitPriceText.isNotBlank()) {
                val part = selectedPart!!
                val qty = qtyText.trim().toIntOrNull()
                val price = unitPriceText.trim().replace(",", ".").toDoubleOrNull()
                if (qty == null || qty < 1 || price == null || price <= 0.0) {
                    statusMsg = "Revisa la cantidad y el precio de la pieza seleccionada."
                    statusIsError = true
                    return
                }
                itemsToSend = itemsToSend + CreditNoteDraftItem(
                    sku = part.sku,
                    name = part.name,
                    qty = qty,
                    unitPrice = price,
                )
            }
            if (itemsToSend.isEmpty()) {
                statusMsg = "Busca una pieza, escribe cantidad y precio, y agrégala a la nota."
                statusIsError = true
                return
            }
            val totalNote = itemsToSend.sumOf { it.qty * it.unitPrice }
            loading = true
            statusMsg = null
            scope.launch {
                api.addClientNote(
                    baseUrl = serverUrl,
                    code = client.code,
                    noteType = "charge",
                    items = itemsToSend,
                ).fold(
                    onSuccess = { updated ->
                        client = updated
                        onClientUpdated(updated)
                        statusMsg = "Nota sumada: $${String.format(Locale.US, "%.2f", totalNote)} · Deuda actual: $${String.format(Locale.US, "%.2f", updated.balance)}"
                        statusIsError = false
                        draftItems = emptyList()
                        selectedPart = null
                        partResults = emptyList()
                        partQuery = ""
                        qtyText = "1"
                        unitPriceText = ""
                        loadNotes()
                    },
                    onFailure = { err ->
                        statusMsg = err.localizedMessage ?: "No se pudo guardar la nota."
                        statusIsError = true
                        loading = false
                    },
                )
            }
        } else {
            val amount = payAmountText.trim().replace(",", ".").toDoubleOrNull()
            if (amount == null || amount <= 0.0) {
                statusMsg = "Escribe un monto de abono válido mayor a 0."
                statusIsError = true
                return
            }
            loading = true
            statusMsg = null
            scope.launch {
                api.addClientNote(
                    baseUrl = serverUrl,
                    code = client.code,
                    amount = amount,
                    description = payDescText.trim(),
                    noteType = "payment",
                ).fold(
                    onSuccess = { updated ->
                        client = updated
                        onClientUpdated(updated)
                        statusMsg = "Abono registrado: $${String.format(Locale.US, "%.2f", amount)} · Deuda actual: $${String.format(Locale.US, "%.2f", updated.balance)}"
                        statusIsError = false
                        payAmountText = ""
                        payDescText = ""
                        loadNotes()
                    },
                    onFailure = { err ->
                        statusMsg = err.localizedMessage ?: "No se pudo registrar el abono."
                        statusIsError = true
                        loading = false
                    },
                )
            }
        }
    }

    fun deleteNote(note: ClientNoteItem) {
        loading = true
        statusMsg = null
        scope.launch {
            api.deleteClientNote(serverUrl, note.id).fold(
                onSuccess = { updated ->
                    client = updated
                    onClientUpdated(updated)
                    statusMsg = "Nota eliminada · Deuda actual: $${String.format(Locale.US, "%.2f", updated.balance)}"
                    statusIsError = false
                    loadNotes()
                },
                onFailure = {
                    statusMsg = "No se pudo eliminar la nota."
                    statusIsError = true
                    loading = false
                },
            )
        }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
                title = {
                    Column {
                        Text("Notas y Deuda", fontWeight = FontWeight.Bold)
                        Text(
                            client.name,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                        )
                    }
                },
                navigationIcon = {
                    TextButton(onClick = onBack) { Text("Volver") }
                },
            )
        },
    ) { innerPadding ->
        LazyColumn(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .padding(innerPadding)
                .navigationBarsPadding()
                .imePadding()
                .padding(horizontal = 14.dp, vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            contentPadding = PaddingValues(bottom = 24.dp),
        ) {
            item {
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(Modifier.padding(14.dp)) {
                        Text(
                            text = client.name,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                        )
                        val info = buildList {
                            if (client.rif.isNotBlank()) add("RIF/CI: ${client.rif}")
                            if (client.phone.isNotBlank()) add("Tel: ${client.phone}")
                            if (client.creditLimit > 0.0) add("Límite: $${String.format(Locale.US, "%.2f", client.creditLimit)}")
                            if (client.creditDays > 0) add("${client.creditDays} días")
                        }
                        if (info.isNotEmpty()) {
                            Text(
                                text = info.joinToString(" · "),
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                            )
                        }
                        if (client.address.isNotBlank()) {
                            Text(
                                text = "Dirección: ${client.address}",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                            )
                        }
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = "Deuda actual: $${String.format(Locale.US, "%.2f", client.balance)}",
                            style = MaterialTheme.typography.titleLarge,
                            fontWeight = FontWeight.Bold,
                            color = if (client.balance > 0.0) StockRed else StockGreen,
                        )
                        if (client.balance > 0.0) {
                            val dateLabel = client.balanceUpdatedAt.ifBlank { "Saldo inicial Valery" }
                            Text(
                                text = "Fecha de deuda: $dateLabel",
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = StockRed,
                            )
                        }
                    }
                }
            }

            item {
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier.padding(12.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            FilterChip(
                                selected = noteType == "charge",
                                onClick = { noteType = "charge" },
                                label = { Text("+ Nota de piezas") },
                            )
                            FilterChip(
                                selected = noteType == "payment",
                                onClick = { noteType = "payment" },
                                label = { Text("- Abono / Pago") },
                            )
                        }

                        if (noteType == "charge") {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                OutlinedTextField(
                                    value = partQuery,
                                    onValueChange = { partQuery = it },
                                    label = { Text("Buscar pieza (nombre o código)") },
                                    singleLine = true,
                                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                                    keyboardActions = KeyboardActions(onSearch = { searchParts() }),
                                    modifier = Modifier.weight(1f),
                                )
                                Spacer(Modifier.width(8.dp))
                                Button(
                                    onClick = { searchParts() },
                                    enabled = partQuery.isNotBlank() && !searchingParts,
                                ) {
                                    Text("Buscar")
                                }
                            }

                            if (searchingParts) {
                                CircularProgressIndicator(modifier = Modifier.align(Alignment.CenterHorizontally))
                            }

                            if (selectedPart == null && partResults.isNotEmpty()) {
                                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    partResults.forEach { p ->
                                        Surface(
                                            shape = RoundedCornerShape(8.dp),
                                            color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.5f),
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .clickable {
                                                    selectedPart = p
                                                    qtyText = "1"
                                                    unitPriceText = ""
                                                },
                                        ) {
                                            Column(Modifier.padding(10.dp)) {
                                                Text(p.name, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodySmall)
                                                Text(
                                                    "Cód: ${p.sku} · Stock: ${p.stock}",
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                                )
                                            }
                                        }
                                    }
                                }
                            }

                            selectedPart?.let { p ->
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.6f),
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Row(
                                        modifier = Modifier.padding(10.dp),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Column(Modifier.weight(1f)) {
                                            Text(p.name, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodySmall)
                                            Text("Código: ${p.sku}", style = MaterialTheme.typography.labelSmall)
                                        }
                                        TextButton(onClick = { selectedPart = null }) {
                                            Text("Cambiar")
                                        }
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                                    OutlinedTextField(
                                        value = qtyText,
                                        onValueChange = { qtyText = it.filter { c -> c.isDigit() }.take(4) },
                                        label = { Text("Cant.") },
                                        singleLine = true,
                                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                                        modifier = Modifier.weight(0.7f),
                                    )
                                    OutlinedTextField(
                                        value = unitPriceText,
                                        onValueChange = { unitPriceText = it },
                                        label = { Text("Precio c/u ($)") },
                                        singleLine = true,
                                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                        modifier = Modifier.weight(1.3f),
                                    )
                                }
                                OutlinedButton(
                                    onClick = { addDraftItem() },
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    Text("+ Agregar pieza a la nota", fontWeight = FontWeight.Bold)
                                }
                            }

                            if (draftItems.isNotEmpty()) {
                                val draftTotal = draftItems.sumOf { it.qty * it.unitPrice }
                                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Text("Piezas en esta nota:", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
                                    draftItems.forEachIndexed { idx, it ->
                                        val sub = it.qty * it.unitPrice
                                        Row(
                                            modifier = Modifier.fillMaxWidth(),
                                            horizontalArrangement = Arrangement.SpaceBetween,
                                            verticalAlignment = Alignment.CenterVertically,
                                        ) {
                                            Text(
                                                text = "${it.qty}x ${it.name} ($${String.format(Locale.US, "%.2f", it.unitPrice)}) = $${String.format(Locale.US, "%.2f", sub)}",
                                                style = MaterialTheme.typography.bodySmall,
                                                modifier = Modifier.weight(1f),
                                            )
                                            TextButton(
                                                onClick = { draftItems = draftItems.filterIndexed { i, _ -> i != idx } },
                                                contentPadding = PaddingValues(horizontal = 6.dp),
                                            ) {
                                                Text("Quitar", color = StockRed, style = MaterialTheme.typography.labelSmall)
                                            }
                                        }
                                    }
                                    Text(
                                        text = "Total de la nota: $${String.format(Locale.US, "%.2f", draftTotal)}",
                                        style = MaterialTheme.typography.titleSmall,
                                        fontWeight = FontWeight.Bold,
                                        color = StockRed,
                                    )
                                }
                            }
                        } else {
                            OutlinedTextField(
                                value = payAmountText,
                                onValueChange = { payAmountText = it },
                                label = { Text("Monto del abono ($)") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            OutlinedTextField(
                                value = payDescText,
                                onValueChange = { payDescText = it },
                                label = { Text("Observación (opcional)") },
                                singleLine = true,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }

                        Button(
                            onClick = { submitNote() },
                            enabled = !loading,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (noteType == "charge") StockGreen else MaterialTheme.colorScheme.primary,
                            ),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = if (noteType == "charge") "+ Guardar nota y sumar a deuda" else "- Registrar abono / pago",
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }
            }

            statusMsg?.let { msg ->
                item {
                    Card(
                        shape = RoundedCornerShape(10.dp),
                        colors = CardDefaults.cardColors(
                            containerColor = if (statusIsError) StockRed.copy(alpha = 0.14f) else StockGreen.copy(alpha = 0.14f),
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = msg,
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                            color = if (statusIsError) StockRed else StockGreen,
                            modifier = Modifier.padding(12.dp),
                        )
                    }
                }
            }

            item {
                Text(
                    text = "Historial de notas (${notes.size})",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
            }

            if (loading && notes.isEmpty()) {
                item {
                    Box(Modifier.fillMaxWidth().padding(16.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator()
                    }
                }
            } else if (notes.isEmpty()) {
                item {
                    Text(
                        text = "Todavía no hay notas registradas para este cliente.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            } else {
                items(notes, key = { it.id }) { note ->
                    val isCharge = note.noteType != "payment"
                    Card(
                        shape = RoundedCornerShape(10.dp),
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Column(Modifier.padding(12.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Text(
                                    text = if (isCharge) "Nota de piezas" else "Abono / Pago",
                                    style = MaterialTheme.typography.bodyMedium,
                                    fontWeight = FontWeight.Bold,
                                )
                                Text(
                                    text = "${if (isCharge) "+" else "-"}$${String.format(Locale.US, "%.2f", note.amount)}",
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.Bold,
                                    color = if (isCharge) StockRed else StockGreen,
                                )
                            }
                            if (note.description.isNotBlank()) {
                                Spacer(Modifier.height(4.dp))
                                Text(
                                    text = note.description,
                                    style = MaterialTheme.typography.bodySmall,
                                )
                            }
                            Spacer(Modifier.height(4.dp))
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                val origin = if (note.createdBy == "phone") "Teléfono" else "PC"
                                Text(
                                    text = "${note.createdAt} · $origin",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                TextButton(
                                    onClick = { deleteNote(note) },
                                    enabled = !loading,
                                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 0.dp),
                                ) {
                                    Text("Borrar", color = StockRed, style = MaterialTheme.typography.labelSmall)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
