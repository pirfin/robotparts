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
    val aiMode: String,
)
