package com.example.robotparts.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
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
import com.example.robotparts.data.PartItem
import com.example.robotparts.data.RobotApiClient
import com.example.robotparts.ui.theme.StockGreen
import com.example.robotparts.ui.theme.StockRed
import kotlinx.coroutines.launch

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WarehouseScreen(
    serverUrl: String,
    onBack: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val api = remember { RobotApiClient() }

    var shelf by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    var results by remember { mutableStateOf<List<PartItem>>(emptyList()) }
    var shelfParts by remember { mutableStateOf<List<PartItem>?>(null) }
    var selected by remember { mutableStateOf<PartItem?>(null) }
    var countText by remember { mutableStateOf("") }
    var shelfNameText by remember { mutableStateOf("") }
    var shelfCodeText by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    var messageIsError by remember { mutableStateOf(false) }
    var savedCount by remember { mutableStateOf(0) }

    fun search() {
        val q = query.trim()
        if (q.isEmpty() || loading) return
        loading = true
        message = null
        scope.launch {
            api.searchParts(serverUrl, q).fold(
                onSuccess = {
                    results = it.take(8)
                    if (it.isEmpty()) {
                        message = "No encontré piezas con \"$q\"."
                        messageIsError = true
                    }
                },
                onFailure = {
                    message = "No hay conexión con la PC."
                    messageIsError = true
                },
            )
            loading = false
        }
    }

    fun selectPart(p: PartItem) {
        selected = p
        countText = p.stock.toString()
        shelfNameText = p.shelfName
        shelfCodeText = p.shelfCode
        if (shelf.isBlank() && p.shelf.isNotBlank()) shelf = p.shelf
        message = null
    }

    fun loadShelf() {
        val s = shelf.trim()
        if (s.isEmpty() || loading) return
        loading = true
        scope.launch {
            api.listShelf(serverUrl, s).fold(
                onSuccess = { shelfParts = it },
                onFailure = {
                    message = "No hay conexión con la PC."
                    messageIsError = true
                },
            )
            loading = false
        }
    }

    fun save() {
        val part = selected ?: return
        val count = countText.trim().toIntOrNull()
        val shelfNumber = shelf.trim().toIntOrNull()
        if (count == null || count < 0) {
            message = "Escribe cuántas piezas hay (un número)."
            messageIsError = true
            return
        }
        if (shelfNumber == null || shelfNumber !in 1..27) {
            message = "La estantería debe ser un número del 1 al 27."
            messageIsError = true
            return
        }
        loading = true
        scope.launch {
            api.saveStocktake(
                baseUrl = serverUrl,
                sku = part.sku,
                stock = count,
                shelf = shelfNumber.toString(),
                shelfCode = shelfCodeText.trim(),
                shelfName = shelfNameText.trim(),
            ).fold(
                onSuccess = {
                    savedCount += 1
                    message = "Guardado: ${it.name} · ${it.stock} piezas · Estantería ${it.shelf}"
                    messageIsError = false
                    selected = null
                    results = emptyList()
                    query = ""
                    if (shelfParts != null) loadShelf()
                },
                onFailure = {
                    message = "No se pudo guardar: ${it.localizedMessage ?: "sin respuesta"}"
                    messageIsError = true
                },
            )
            loading = false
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
                        Text("Almacén", fontWeight = FontWeight.Bold)
                        if (savedCount > 0) {
                            Text(
                                "$savedCount piezas actualizadas hoy",
                                style = MaterialTheme.typography.labelSmall,
                                color = StockGreen,
                            )
                        }
                    }
                },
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
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                "1. Elige la estantería donde estás",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = shelf,
                    onValueChange = { v -> shelf = v.filter { it.isDigit() }.take(2) },
                    label = { Text("Estantería (1-27)") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.width(8.dp))
                OutlinedButton(onClick = { loadShelf() }, enabled = shelf.isNotBlank() && !loading) {
                    Text("Ver lo que hay")
                }
            }

            shelfParts?.let { list ->
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                ) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            "Estantería $shelf: ${list.size} piezas registradas",
                            fontWeight = FontWeight.Bold,
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        list.take(30).forEach { p ->
                            Text(
                                "• ${p.shelfName.ifBlank { p.name }} — ${p.stock} pz" +
                                    if (p.shelfCode.isNotBlank()) " (${p.shelfCode})" else "",
                                style = MaterialTheme.typography.bodySmall,
                                modifier = Modifier.clickable { selectPart(p) },
                            )
                        }
                        if (list.size > 30) {
                            Text("… y ${list.size - 30} más", style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
            }

            Text(
                "2. Busca la pieza",
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.Bold,
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    label = { Text("Código Valery, código de estante o nombre") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { search() }),
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.width(8.dp))
                Button(onClick = { search() }, enabled = query.isNotBlank() && !loading) {
                    Text("Buscar")
                }
            }

            if (loading) {
                CircularProgressIndicator(modifier = Modifier.align(Alignment.CenterHorizontally))
            }

            if (selected == null) {
                results.forEach { p ->
                    Card(
                        shape = RoundedCornerShape(12.dp),
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { selectPart(p) },
                    ) {
                        Column(Modifier.padding(12.dp)) {
                            Text(p.name, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.bodyMedium)
                            Text(
                                "Código Valery: ${p.sku} · Sistema: ${p.stock} pz" +
                                    if (p.shelf.isNotBlank()) " · Estantería ${p.shelf}" else " · Sin estantería",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            if (p.shelfName.isNotBlank() || p.shelfCode.isNotBlank()) {
                                Text(
                                    "En el estante: ${p.shelfName} ${p.shelfCode}".trim(),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.primary,
                                )
                            }
                        }
                    }
                }
            }

            selected?.let { p ->
                Text(
                    "3. Anota lo que hay en el almacén",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                )
                Card(
                    shape = RoundedCornerShape(12.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
                ) {
                    Column(Modifier.padding(12.dp)) {
                        Text(p.name, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.onPrimaryContainer)
                        Text(
                            "Código Valery: ${p.sku} · En el sistema: ${p.stock} pz",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                        )
                    }
                }
                OutlinedTextField(
                    value = countText,
                    onValueChange = { v -> countText = v.filter { it.isDigit() }.take(6) },
                    label = { Text("¿Cuántas piezas hay?") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = shelfNameText,
                    onValueChange = { shelfNameText = it },
                    label = { Text("¿Cómo se llama en el estante?") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = shelfCodeText,
                    onValueChange = { shelfCodeText = it },
                    label = { Text("Código del estante") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = { selected = null },
                        modifier = Modifier.weight(1f),
                    ) { Text("Cancelar") }
                    Button(
                        onClick = { save() },
                        enabled = !loading,
                        modifier = Modifier.weight(2f),
                    ) { Text("Guardar en el sistema") }
                }
            }

            message?.let {
                Text(
                    it,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.Bold,
                    color = if (messageIsError) StockRed else StockGreen,
                )
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}
