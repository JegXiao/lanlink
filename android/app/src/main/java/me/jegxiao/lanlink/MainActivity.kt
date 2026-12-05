package me.jegxiao.lanlink

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import me.jegxiao.lanlink.service.LanLinkService
import me.jegxiao.lanlink.ui.AppRoot
import me.jegxiao.lanlink.ui.theme.LanLinkTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        handlePairingIntent(intent)
        val graph = (application as LanLinkApp).graph
        if (graph.store.isEnabled()) {
            LanLinkService.start(this)
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                200,
            )
        }
        setContent {
            LanLinkTheme {
                AppRoot(graph)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (handlePairingIntent(intent)) {
            recreate()
        }
    }

    private fun handlePairingIntent(intent: Intent?): Boolean {
        val data = intent?.data ?: return false
        if (data.scheme != "lanlink" || data.host != "pair") return false
        val host = data.getQueryParameter("host")?.takeIf { it.isNotBlank() } ?: return false
        val token = data.getQueryParameter("token")?.takeIf { it.isNotBlank() } ?: return false
        val port = data.getQueryParameter("port")?.toIntOrNull() ?: 8765
        val name = data.getQueryParameter("name") ?: ""
        val graph = (application as LanLinkApp).graph
        graph.store.savePairing(host, port, token, name)
        graph.client.reconnect()
        Toast.makeText(this, "已配对 ${name.ifBlank { host }}", Toast.LENGTH_SHORT).show()
        return true
    }
}