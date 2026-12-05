package com.example.robotparts.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

class RobotApiClient {

    suspend fun checkHealth(baseUrl: String): HealthStatus = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val url = URL("$cleanBase/health")
            connection = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 5000
                readTimeout = 5000
                setRequestProperty("Accept", "application/json")
            }

            val code = connection.responseCode
            val body = readResponse(connection)
            if (code in 200..299) {
                val json = JSONObject(body)
                HealthStatus(
                    isConnected = json.optString("status") == "ok",
                    storeName = json.optString("store", "RobotParts Pesados"),
                    ollamaConnected = json.optBoolean("ollama_connected", false),
                    ollamaModel = json.optString("ollama_model", ""),
                    totalParts = json.optInt("total_parts", 0),
                )
            } else {
                HealthStatus(
                    isConnected = false,
                    errorMessage = "Servidor respondió con código HTTP $code",
                )
            }
        } catch (e: Exception) {
            HealthStatus(
                isConnected = false,
                errorMessage = "No se pudo conectar a $cleanBase (${e.localizedMessage ?: "sin respuesta"})",
            )
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun sendMessage(
        baseUrl: String,
        sessionId: String,
        message: String,
    ): Result<ChatReply> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val url = URL("$cleanBase/chat")
            val payload = JSONObject().apply {
                put("session_id", sessionId)
                put("message", message)
            }

            connection = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 8000
                readTimeout = 65000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setRequestProperty("Accept", "application/json")
            }

            OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use { writer ->
                writer.write(payload.toString())
                writer.flush()
            }

            val code = connection.responseCode
            val body = readResponse(connection)
            if (code in 200..299) {
                val json = JSONObject(body)
                val reply = json.optString("reply", "")
                val aiMode = json.optString("ai_mode", "fallback")
                val parts = parseParts(json.optJSONArray("parts"))
                val clients = parseClients(json.optJSONArray("clients"))
                Result.success(ChatReply(reply = reply, parts = parts, clients = clients, aiMode = aiMode))
            } else {
                Result.failure(Exception("Error HTTP $code: $body"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun resetChat(baseUrl: String, sessionId: String) = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val url = URL("$cleanBase/chat/reset")
            val payload = JSONObject().apply { put("session_id", sessionId) }
            connection = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 4000
                readTimeout = 4000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
            OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                it.write(payload.toString())
                it.flush()
            }
            connection.responseCode
        } catch (_: Exception) {
            // Best-effort reset
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun searchParts(baseUrl: String, query: String): Result<List<PartItem>> =
        withContext(Dispatchers.IO) {
            val cleanBase = ServerConfig.normalizeUrl(baseUrl)
            var connection: HttpURLConnection? = null
            try {
                val q = java.net.URLEncoder.encode(query, "UTF-8")
                connection = (URL("$cleanBase/inventory?q=$q").openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 6000
                    readTimeout = 15000
                    setRequestProperty("Accept", "application/json")
                }
                val code = connection.responseCode
                val body = readResponse(connection)
                if (code in 200..299) {
                    Result.success(parseParts(JSONObject(body).optJSONArray("parts")))
                } else {
                    Result.failure(Exception("Error HTTP $code"))
                }
            } catch (e: Exception) {
                Result.failure(e)
            } finally {
                connection?.disconnect()
            }
        }

    suspend fun listShelf(baseUrl: String, shelf: String): Result<List<PartItem>> =
        withContext(Dispatchers.IO) {
            val cleanBase = ServerConfig.normalizeUrl(baseUrl)
            var connection: HttpURLConnection? = null
            try {
                val s = java.net.URLEncoder.encode(shelf, "UTF-8")
                connection = (URL("$cleanBase/shelves/$s").openConnection() as HttpURLConnection).apply {
                    requestMethod = "GET"
                    connectTimeout = 6000
                    readTimeout = 15000
                    setRequestProperty("Accept", "application/json")
                }
                val code = connection.responseCode
                val body = readResponse(connection)
                if (code in 200..299) {
                    Result.success(parseParts(JSONObject(body).optJSONArray("parts")))
                } else {
                    Result.failure(Exception("Error HTTP $code"))
                }
            } catch (e: Exception) {
                Result.failure(e)
            } finally {
                connection?.disconnect()
            }
        }

    suspend fun saveStocktake(
        baseUrl: String,
        sku: String,
        stock: Int,
        shelf: String,
        shelfCode: String,
        shelfName: String,
    ): Result<PartItem> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val skuEnc = java.net.URLEncoder.encode(sku, "UTF-8").replace("+", "%20")
            val payload = JSONObject().apply {
                put("stock", stock)
                put("shelf", shelf)
                put("shelf_code", shelfCode)
                put("shelf_name", shelfName)
            }
            connection = (URL("$cleanBase/inventory/$skuEnc/stocktake").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 6000
                readTimeout = 15000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setRequestProperty("Accept", "application/json")
            }
            OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                it.write(payload.toString())
                it.flush()
            }
            val code = connection.responseCode
            val body = readResponse(connection)
            if (code in 200..299) {
                val wrapped = JSONArray().put(JSONObject(body))
                val part = parseParts(wrapped).firstOrNull()
                if (part != null) Result.success(part) else Result.failure(Exception("Respuesta vacía"))
            } else {
                Result.failure(Exception("Error HTTP $code: $body"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun searchClients(
        baseUrl: String,
        query: String? = null,
        creditOnly: Boolean = false,
        debtOnly: Boolean = false,
        creditFilter: String = "all",
        field: String = "all",
        sort: String = "default",
    ): Result<ClientsResponse> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val params = mutableListOf<String>()
            val trimmed = query?.trim().orEmpty()
            if (trimmed.isNotEmpty()) {
                val enc = java.net.URLEncoder.encode(trimmed, "UTF-8")
                params.add("q=$enc")
            }
            if (creditOnly) {
                params.add("credit_only=true")
            }
            if (debtOnly) {
                params.add("debt_only=true")
            }
            if (creditFilter != "all") {
                params.add("credit_filter=$creditFilter")
            }
            if (field != "all") {
                params.add("field=$field")
            }
            if (sort != "default") {
                params.add("sort=$sort")
            }
            val qs = if (params.isNotEmpty()) "?${params.joinToString("&")}" else ""
            connection = (URL("$cleanBase/clients$qs").openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 15000
                setRequestProperty("Accept", "application/json")
            }
            val code = connection.responseCode
            val body = readResponse(connection)
            if (code in 200..299) {
                val json = JSONObject(body)
                Result.success(
                    ClientsResponse(
                        totalClients = json.optInt("total_clients", 0),
                        creditClients = json.optInt("credit_clients", 0),
                        clients = parseClients(json.optJSONArray("clients")),
                    )
                )
            } else {
                Result.failure(Exception("Error HTTP $code"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    private fun parseClient(obj: JSONObject): ClientItem = ClientItem(
        code = obj.optString("code"),
        name = obj.optString("name"),
        rif = obj.optString("rif"),
        phone = obj.optString("phone"),
        address = obj.optString("address"),
        contact = obj.optString("contact"),
        hasCredit = obj.optBoolean("has_credit", false),
        creditLimit = obj.optDouble("credit_limit", 0.0),
        creditDays = obj.optInt("credit_days", 0),
        balance = obj.optDouble("balance", 0.0),
        balanceUpdatedAt = obj.optString("balance_updated_at"),
        status = obj.optString("status"),
        notes = obj.optString("notes"),
    )

    private fun parseClients(array: JSONArray?): List<ClientItem> {
        if (array == null) return emptyList()
        val list = mutableListOf<ClientItem>()
        for (i in 0 until array.length()) {
            val obj = array.optJSONObject(i) ?: continue
            list.add(parseClient(obj))
        }
        return list
    }

    private fun parseClientNotes(array: JSONArray?): List<ClientNoteItem> {
        if (array == null) return emptyList()
        val list = mutableListOf<ClientNoteItem>()
        for (i in 0 until array.length()) {
            val obj = array.optJSONObject(i) ?: continue
            list.add(
                ClientNoteItem(
                    id = obj.optInt("id"),
                    clientCode = obj.optString("client_code"),
                    noteType = obj.optString("note_type", "charge"),
                    amount = obj.optDouble("amount", 0.0),
                    description = obj.optString("description"),
                    invoiceRef = obj.optString("invoice_ref"),
                    createdBy = obj.optString("created_by", "pc"),
                    createdAt = obj.optString("created_at"),
                )
            )
        }
        return list
    }

    suspend fun getClientNotes(
        baseUrl: String,
        code: String,
    ): Result<ClientNotesResponse> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val codeEnc = java.net.URLEncoder.encode(code, "UTF-8").replace("+", "%20")
            connection = (URL("$cleanBase/clients/$codeEnc/notes").openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 6000
                readTimeout = 15000
                setRequestProperty("Accept", "application/json")
            }
            val respCode = connection.responseCode
            val body = readResponse(connection)
            if (respCode in 200..299) {
                val json = JSONObject(body)
                val clientObj = json.getJSONObject("client")
                Result.success(
                    ClientNotesResponse(
                        client = parseClient(clientObj),
                        notes = parseClientNotes(json.optJSONArray("notes")),
                    )
                )
            } else {
                Result.failure(Exception("Error HTTP $respCode"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun createClient(
        baseUrl: String,
        name: String,
        rif: String,
        phone: String,
        address: String,
        hasCredit: Boolean,
        creditLimit: Double = 0.0,
        creditDays: Int = 0,
    ): Result<ClientItem> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val payload = JSONObject().apply {
                put("name", name)
                put("rif", rif)
                put("phone", phone)
                put("address", address)
                put("has_credit", hasCredit)
                put("credit_limit", creditLimit)
                put("credit_days", creditDays)
            }
            connection = (URL("$cleanBase/clients").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 6000
                readTimeout = 15000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setRequestProperty("Accept", "application/json")
            }
            OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                it.write(payload.toString())
                it.flush()
            }
            val respCode = connection.responseCode
            val body = readResponse(connection)
            if (respCode in 200..299) {
                Result.success(parseClient(JSONObject(body)))
            } else {
                val detail = try {
                    JSONObject(body).optString("detail", "Error HTTP $respCode")
                } catch (_: Exception) {
                    "Error HTTP $respCode"
                }
                Result.failure(Exception(detail))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun addClientNote(
        baseUrl: String,
        code: String,
        amount: Double? = null,
        description: String = "",
        noteType: String = "charge",
        items: List<CreditNoteDraftItem>? = null,
    ): Result<ClientItem> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            val codeEnc = java.net.URLEncoder.encode(code, "UTF-8").replace("+", "%20")
            val payload = JSONObject().apply {
                if (amount != null) put("amount", amount)
                put("description", description)
                put("note_type", noteType)
                put("created_by", "phone")
                if (!items.isNullOrEmpty()) {
                    val arr = JSONArray()
                    items.forEach { it ->
                        arr.put(
                            JSONObject().apply {
                                put("sku", it.sku)
                                put("name", it.name)
                                put("qty", it.qty)
                                put("unit_price", it.unitPrice)
                            }
                        )
                    }
                    put("items", arr)
                }
            }
            connection = (URL("$cleanBase/clients/$codeEnc/notes").openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                connectTimeout = 6000
                readTimeout = 15000
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                setRequestProperty("Accept", "application/json")
            }
            OutputStreamWriter(connection.outputStream, Charsets.UTF_8).use {
                it.write(payload.toString())
                it.flush()
            }
            val respCode = connection.responseCode
            val body = readResponse(connection)
            if (respCode in 200..299) {
                val json = JSONObject(body)
                Result.success(parseClient(json.getJSONObject("client")))
            } else {
                val detail = try {
                    JSONObject(body).optString("detail", "Error HTTP $respCode")
                } catch (_: Exception) {
                    "Error HTTP $respCode"
                }
                Result.failure(Exception(detail))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    suspend fun deleteClientNote(
        baseUrl: String,
        noteId: Int,
    ): Result<ClientItem> = withContext(Dispatchers.IO) {
        val cleanBase = ServerConfig.normalizeUrl(baseUrl)
        var connection: HttpURLConnection? = null
        try {
            connection = (URL("$cleanBase/clients/notes/$noteId").openConnection() as HttpURLConnection).apply {
                requestMethod = "DELETE"
                connectTimeout = 6000
                readTimeout = 15000
                setRequestProperty("Accept", "application/json")
            }
            val respCode = connection.responseCode
            val body = readResponse(connection)
            if (respCode in 200..299) {
                val json = JSONObject(body)
                Result.success(parseClient(json.getJSONObject("client")))
            } else {
                Result.failure(Exception("Error HTTP $respCode"))
            }
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            connection?.disconnect()
        }
    }

    private fun parseParts(array: JSONArray?): List<PartItem> {
        if (array == null) return emptyList()
        val list = mutableListOf<PartItem>()
        for (i in 0 until array.length()) {
            val obj = array.optJSONObject(i) ?: continue
            list.add(
                PartItem(
                    sku = obj.optString("sku"),
                    oemRef = obj.optString("oem_ref"),
                    name = obj.optString("name"),
                    category = obj.optString("category"),
                    brand = obj.optString("brand"),
                    compatibleModels = obj.optString("compatible_models"),
                    price = obj.optDouble("price", 0.0),
                    stock = obj.optInt("stock", 0),
                    location = obj.optString("location"),
                    description = obj.optString("description"),
                    shelf = obj.optString("shelf"),
                    shelfCode = obj.optString("shelf_code"),
                    shelfName = obj.optString("shelf_name"),
                    countedAt = obj.optString("counted_at"),
                    isSupplier = obj.optBoolean("is_supplier", false),
                    supplierName = obj.optString("supplier_name"),
                    contact = obj.optString("contact"),
                    supplierExist = obj.optString("supplier_exist"),
                )
            )
        }
        return list
    }

    private fun readResponse(connection: HttpURLConnection): String {
        val stream = if (connection.responseCode in 200..299) {
            connection.inputStream
        } else {
            connection.errorStream
        } ?: return ""
        return BufferedReader(InputStreamReader(stream, Charsets.UTF_8)).use { it.readText() }
    }
}
