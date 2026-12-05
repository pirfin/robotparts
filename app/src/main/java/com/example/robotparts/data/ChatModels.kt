package com.example.robotparts.data

import java.util.UUID

data class PartItem(
    val sku: String,
    val oemRef: String,
    val name: String,
    val category: String,
    val brand: String,
    val compatibleModels: String,
    val price: Double,
    val stock: Int,
    val location: String,
    val description: String,
    val shelf: String = "",
    val shelfCode: String = "",
    val shelfName: String = "",
    val countedAt: String = "",
    val isSupplier: Boolean = false,
    val supplierName: String = "",
    val contact: String = "",
    val supplierExist: String = "",
)

data class ChatMessage(
    val id: String = UUID.randomUUID().toString(),
    val text: String,
    val isFromUser: Boolean,
    val parts: List<PartItem> = emptyList(),
    val clients: List<ClientItem> = emptyList(),
    val aiMode: String? = null,
    val isError: Boolean = false,
)

data class HealthStatus(
    val isConnected: Boolean,
    val storeName: String = "RobotParts Pesados",
    val ollamaConnected: Boolean = false,
    val ollamaModel: String = "",
    val totalParts: Int = 0,
    val errorMessage: String? = null,
)

data class ChatReply(
    val reply: String,
    val parts: List<PartItem>,
    val clients: List<ClientItem> = emptyList(),
    val aiMode: String,
)

data class ClientItem(
    val code: String,
    val name: String,
    val rif: String,
    val phone: String,
    val address: String,
    val contact: String,
    val hasCredit: Boolean,
    val creditLimit: Double,
    val creditDays: Int,
    val balance: Double,
    val balanceUpdatedAt: String = "",
    val status: String,
    val notes: String,
)

data class ClientsResponse(
    val totalClients: Int,
    val creditClients: Int,
    val clients: List<ClientItem>,
)

data class ClientNoteItem(
    val id: Int,
    val clientCode: String,
    val noteType: String,
    val amount: Double,
    val description: String,
    val invoiceRef: String,
    val createdBy: String,
    val createdAt: String,
)

data class ClientNotesResponse(
    val client: ClientItem,
    val notes: List<ClientNoteItem>,
)

data class CreditNoteDraftItem(
    val sku: String,
    val name: String,
    val qty: Int,
    val unitPrice: Double,
)
