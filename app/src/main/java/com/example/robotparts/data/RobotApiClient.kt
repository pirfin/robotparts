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
                Result.success(ChatReply(reply = reply, parts = parts, aiMode = aiMode))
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
