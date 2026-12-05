package me.jegxiao.lanlink.data

import android.content.Context
import android.os.Build
import java.util.UUID

class ConfigStore(context: Context) {
    private val prefs = context.getSharedPreferences("lanlink", Context.MODE_PRIVATE)
    private var cached: Settings = read()

    private fun read(): Settings {
        var deviceId = prefs.getString("device_id", "") ?: ""
        if (deviceId.isBlank()) {
            deviceId = UUID.randomUUID().toString()
            prefs.edit().putString("device_id", deviceId).apply()
        }
        val name = prefs.getString("device_name", "")?.takeIf { it.isNotBlank() }
            ?: (Build.MODEL?.ifBlank { "Android" } ?: "Android")
        return Settings(
            host = prefs.getString("host", "") ?: "",
            port = prefs.getInt("port", 8765),
            token = prefs.getString("token", "") ?: "",
            pcName = prefs.getString("pc_name", "") ?: "",
            deviceId = deviceId,
            deviceName = name,
            autoAccept = prefs.getBoolean("auto_accept", true),
            saveTreeUri = prefs.getString("save_tree_uri", "") ?: "",
            enabled = prefs.getBoolean("enabled", true),
        )
    }

    fun load(): Settings {
        cached = read()
        return cached
    }

    fun savePairing(host: String, port: Int, token: String, pcName: String) {
        prefs.edit()
            .putString("host", host)
            .putInt("port", port)
            .putString("token", token)
            .putString("pc_name", pcName)
            .apply()
        cached = read()
    }

    fun setAutoAccept(value: Boolean) {
        prefs.edit().putBoolean("auto_accept", value).apply()
        cached = cached.copy(autoAccept = value)
    }

    fun isEnabled(): Boolean = prefs.getBoolean("enabled", true)

    fun setEnabled(value: Boolean) {
        prefs.edit().putBoolean("enabled", value).apply()
        cached = cached.copy(enabled = value)
    }

    fun setDeviceName(name: String) {
        val clean = name.trim().ifBlank { "Android" }
        prefs.edit().putString("device_name", clean).apply()
        cached = cached.copy(deviceName = clean)
    }

    fun setSaveTreeUri(uri: String) {
        prefs.edit().putString("save_tree_uri", uri).apply()
        cached = cached.copy(saveTreeUri = uri)
    }

    fun isFolderPrompted(): Boolean = prefs.getBoolean("folder_prompted", false)

    fun setFolderPrompted() {
        prefs.edit().putBoolean("folder_prompted", true).apply()
    }

    fun setPcName(name: String) {
        prefs.edit().putString("pc_name", name).apply()
        cached = cached.copy(pcName = name)
    }

    fun clearPairing() {
        prefs.edit()
            .remove("host")
            .remove("port")
            .remove("token")
            .remove("pc_name")
            .apply()
        cached = read()
    }
}