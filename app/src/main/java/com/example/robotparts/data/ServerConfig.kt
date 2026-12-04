package com.example.robotparts.data

import android.content.Context

class ServerConfig(context: Context) {
    private val prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    var serverUrl: String
        get() = prefs.getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL
        set(value) {
            val cleaned = normalizeUrl(value)
            prefs.edit().putString(KEY_SERVER_URL, cleaned).apply()
        }

    var voiceOutputEnabled: Boolean
        get() = prefs.getBoolean(KEY_TTS_ENABLED, true)
        set(value) {
            prefs.edit().putBoolean(KEY_TTS_ENABLED, value).apply()
        }

    companion object {
        private const val PREFS_NAME = "robotparts_config"
        private const val KEY_SERVER_URL = "server_url"
        private const val KEY_TTS_ENABLED = "tts_enabled"
        // IP local detectada en la PC; editable desde el diálogo de Ajustes en la app
        const val DEFAULT_SERVER_URL = "http://192.168.100.191:8000"

        fun normalizeUrl(raw: String): String {
            val trimmed = raw.trim().trimEnd('/')
            if (trimmed.isEmpty()) return DEFAULT_SERVER_URL
            return if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
                trimmed
            } else {
                "http://$trimmed"
            }
        }
    }
}
