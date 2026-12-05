package com.example.robotparts.ui

import com.example.robotparts.data.ChatMessage
import com.example.robotparts.data.HealthStatus
import com.example.robotparts.data.RobotApiClient
import com.example.robotparts.data.ServerConfig
import com.example.robotparts.data.ServerDiscovery
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

data class ChatUiState(
    val messages: List<ChatMessage> = listOf(WELCOME_MESSAGE),
    val inputText: String = "",
    val isLoading: Boolean = false,
    val isListening: Boolean = false,
    val isSpeaking: Boolean = false,
    val partialSpeech: String = "",
    val voiceOutputEnabled: Boolean = true,
    val voiceNotice: String? = null,
    val serverUrl: String = ServerConfig.DEFAULT_SERVER_URL,
    val healthStatus: HealthStatus = HealthStatus(isConnected = false),
    val showSettingsDialog: Boolean = false,
    val isTestingConnection: Boolean = false,
) {
    companion object {
        val WELCOME_MESSAGE = ChatMessage(
            id = "welcome",
            text = "¡Hola! Soy tu asistente de RobotParts Pesados. Pregúntame por escrito o usando el micrófono sobre filtros, frenos de aire, suspensión neumática, motor diésel o repuestos 24V para camiones.",
            isFromUser = false,
        )
    }
}

class ChatStateHolder(
    private val scope: CoroutineScope,
    private val config: ServerConfig,
    private val api: RobotApiClient = RobotApiClient(),
    private val discovery: ServerDiscovery = ServerDiscovery(api),
    private val onSpeakReply: (String) -> Unit,
    private val onStopSpeaking: () -> Unit,
) {
    private val sessionId = "android-${UUID.randomUUID().toString().take(8)}"

    private val _uiState = MutableStateFlow(
        ChatUiState(
            serverUrl = config.serverUrl,
            voiceOutputEnabled = config.voiceOutputEnabled,
        )
    )
    val uiState: StateFlow<ChatUiState> = _uiState.asStateFlow()

    init {
        autoConnectToPc()
    }

    fun onInputChanged(value: String) {
        _uiState.update { it.copy(inputText = value, voiceNotice = null) }
    }

    fun onListeningChanged(listening: Boolean) {
        _uiState.update { it.copy(isListening = listening) }
    }

    fun onPartialSpeech(partial: String) {
        _uiState.update { it.copy(partialSpeech = partial) }
    }

    fun onSpeakingChanged(speaking: Boolean) {
        _uiState.update { it.copy(isSpeaking = speaking) }
    }

    fun onVoiceError(message: String) {
        _uiState.update { it.copy(voiceNotice = message) }
    }

    fun toggleVoiceOutput() {
        val newValue = !_uiState.value.voiceOutputEnabled
        config.voiceOutputEnabled = newValue
        if (!newValue) {
            onStopSpeaking()
        }
        _uiState.update { it.copy(voiceOutputEnabled = newValue) }
    }

    fun openSettings() {
        _uiState.update { it.copy(showSettingsDialog = true) }
    }

    fun closeSettings() {
        _uiState.update { it.copy(showSettingsDialog = false) }
    }

    fun testConnection(candidateUrl: String) {
        scope.launch {
            _uiState.update { it.copy(isTestingConnection = true) }
            val status = api.checkHealth(candidateUrl)
            _uiState.update {
                it.copy(
                    healthStatus = status,
                    isTestingConnection = false,
                )
            }
        }
    }

    fun saveServerUrl(newUrl: String) {
        val normalized = ServerConfig.normalizeUrl(newUrl)
        config.serverUrl = normalized
        _uiState.update {
            it.copy(
                serverUrl = normalized,
                showSettingsDialog = false,
            )
        }
        refreshConnection()
    }

    fun autoConnectToPc() {
        val currentUrl = _uiState.value.serverUrl
        scope.launch {
            _uiState.update { it.copy(isTestingConnection = true) }
            val found = discovery.autoDiscover(currentUrl)
            if (found != null) {
                val (url, status) = found
                config.serverUrl = url
                _uiState.update {
                    it.copy(
                        serverUrl = url,
                        healthStatus = status,
                        isTestingConnection = false,
                    )
                }
            } else {
                _uiState.update {
                    it.copy(
                        healthStatus = HealthStatus(
                            isConnected = false,
                            errorMessage = "No se encontró la PC. Abre 'RobotParts PC' en la computadora en el mismo Wi-Fi.",
                        ),
                        isTestingConnection = false,
                    )
                }
            }
        }
    }

    fun refreshConnection() {
        autoConnectToPc()
    }

    fun clearChat() {
        onStopSpeaking()
        val url = _uiState.value.serverUrl
        _uiState.update {
            it.copy(
                messages = listOf(ChatUiState.WELCOME_MESSAGE),
                voiceNotice = null,
            )
        }
        scope.launch {
            api.resetChat(url, sessionId)
        }
    }

    fun sendMessage(overrideText: String? = null) {
        val text = (overrideText ?: _uiState.value.inputText).trim()
        if (text.isEmpty() || _uiState.value.isLoading) return

        onStopSpeaking()

        val userMessage = ChatMessage(text = text, isFromUser = true)
        _uiState.update {
            it.copy(
                messages = it.messages + userMessage,
                inputText = if (overrideText == null) "" else it.inputText,
                isLoading = true,
                voiceNotice = null,
            )
        }

        val currentUrl = _uiState.value.serverUrl
        scope.launch {
            val result = api.sendMessage(
                baseUrl = currentUrl,
                sessionId = sessionId,
                message = text,
            )
            result.fold(
                onSuccess = { reply ->
                    val botMsg = ChatMessage(
                        text = reply.reply,
                        isFromUser = false,
                        parts = reply.parts,
                        clients = reply.clients,
                        aiMode = reply.aiMode,
                    )
                    _uiState.update {
                        it.copy(
                            messages = it.messages + botMsg,
                            isLoading = false,
                            healthStatus = it.healthStatus.copy(isConnected = true, errorMessage = null),
                        )
                    }
                    if (_uiState.value.voiceOutputEnabled) {
                        onSpeakReply(reply.reply)
                    }
                },
                onFailure = { error ->
                    val errMsg = ChatMessage(
                        text = "No pude comunicarme con la PC ($currentUrl). Verifica que el servidor esté encendido y que ambos estén en el mismo Wi-Fi. Detalle: ${error.localizedMessage ?: "sin respuesta"}",
                        isFromUser = false,
                        isError = true,
                    )
                    _uiState.update {
                        it.copy(
                            messages = it.messages + errMsg,
                            isLoading = false,
                            healthStatus = it.healthStatus.copy(isConnected = false),
                        )
                    }
                },
            )
        }
    }
}
