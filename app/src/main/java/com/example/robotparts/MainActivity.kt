package com.example.robotparts

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.ContextCompat
import com.example.robotparts.data.ClientItem
import com.example.robotparts.data.ServerConfig
import com.example.robotparts.ui.ChatScreen
import com.example.robotparts.ui.ChatStateHolder
import com.example.robotparts.ui.ClientsScreen
import com.example.robotparts.ui.WarehouseScreen
import com.example.robotparts.ui.theme.RobotpartsTheme
import com.example.robotparts.voice.VoiceController

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            RobotpartsTheme {
                val context = LocalContext.current
                val scope = rememberCoroutineScope()
                val config = remember { ServerConfig(context) }

                var voiceControllerRef: VoiceController? = remember { null }

                val stateHolder = remember {
                    ChatStateHolder(
                        scope = scope,
                        config = config,
                        onSpeakReply = { text -> voiceControllerRef?.speak(text) },
                        onStopSpeaking = { voiceControllerRef?.stopSpeaking() },
                    )
                }

                val voiceController = remember {
                    VoiceController(
                        context = context,
                        onListeningChanged = { listening ->
                            runOnUiThread { stateHolder.onListeningChanged(listening) }
                        },
                        onPartialResult = { partial ->
                            runOnUiThread { stateHolder.onPartialSpeech(partial) }
                        },
                        onFinalResult = { spoken ->
                            runOnUiThread { stateHolder.sendMessage(overrideText = spoken) }
                        },
                        onSpeakingChanged = { speaking ->
                            runOnUiThread { stateHolder.onSpeakingChanged(speaking) }
                        },
                        onVoiceError = { err ->
                            runOnUiThread { stateHolder.onVoiceError(err) }
                        },
                    ).also { voiceControllerRef = it }
                }

                DisposableEffect(Unit) {
                    onDispose {
                        voiceController.release()
                    }
                }

                val audioPermissionLauncher = rememberLauncherForActivityResult(
                    contract = ActivityResultContracts.RequestPermission(),
                ) { granted ->
                    if (granted) {
                        voiceController.startListening()
                    } else {
                        stateHolder.onVoiceError("Necesitas permitir el acceso al micrófono para hablar con el asistente.")
                    }
                }

                val uiState by stateHolder.uiState.collectAsState()
                var showWarehouse by remember { mutableStateOf(false) }
                var showClients by remember { mutableStateOf(false) }
                var chatSelectedClient by remember { mutableStateOf<ClientItem?>(null) }

                if (showWarehouse) {
                    BackHandler { showWarehouse = false }
                    WarehouseScreen(
                        serverUrl = uiState.serverUrl,
                        onBack = { showWarehouse = false },
                    )
                    return@RobotpartsTheme
                }

                if (showClients || chatSelectedClient != null) {
                    val closeClients = {
                        showClients = false
                        chatSelectedClient = null
                    }
                    BackHandler { closeClients() }
                    ClientsScreen(
                        serverUrl = uiState.serverUrl,
                        initialClient = chatSelectedClient,
                        onBack = closeClients,
                    )
                    return@RobotpartsTheme
                }

                ChatScreen(
                    state = uiState,
                    onInputChanged = stateHolder::onInputChanged,
                    onSendClick = { stateHolder.sendMessage() },
                    onQuickPromptClick = { prompt -> stateHolder.sendMessage(overrideText = prompt) },
                    onMicClick = {
                        if (uiState.isListening) {
                            voiceController.stopListening()
                        } else {
                            val hasPermission = ContextCompat.checkSelfPermission(
                                context,
                                Manifest.permission.RECORD_AUDIO,
                            ) == PackageManager.PERMISSION_GRANTED
                            if (hasPermission) {
                                voiceController.startListening()
                            } else {
                                audioPermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)
                            }
                        }
                    },
                    onToggleVoiceOutput = stateHolder::toggleVoiceOutput,
                    onStopSpeakingClick = { voiceController.stopSpeaking() },
                    onResetChatClick = stateHolder::clearChat,
                    onOpenSettings = stateHolder::openSettings,
                    onOpenWarehouse = { showWarehouse = true },
                    onOpenClients = { showClients = true },
                    onClientCardClick = { client -> chatSelectedClient = client },
                    onCloseSettings = stateHolder::closeSettings,
                    onAutoConnect = stateHolder::autoConnectToPc,
                    onTestConnection = stateHolder::testConnection,
                    onSaveServerUrl = stateHolder::saveServerUrl,
                )
            }
        }
    }
}
