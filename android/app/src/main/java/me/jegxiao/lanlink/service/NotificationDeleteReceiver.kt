package me.jegxiao.lanlink.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationManagerCompat
import me.jegxiao.lanlink.LanLinkApp
import me.jegxiao.lanlink.net.ConnState

/**
 * Restores the "已连接" notification if the user swipes it away. Some
 * Android 14/OEM builds allow dismissing a foreground-service notification;
 * the deleteIntent fires immediately and we post the same notification again.
 */
class NotificationDeleteReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != NotificationHelper.ACTION_RESTORE) return
        val app = context.applicationContext as? LanLinkApp ?: return
        val client = app.graph.client
        if (client.state.value != ConnState.CONNECTED) return
        val name = client.pcName.value
        val text = if (name.isBlank()) "已连接" else "已连接 · $name"
        try {
            NotificationManagerCompat.from(context).notify(
                NotificationHelper.SERVICE_NOTIFICATION_ID,
                NotificationHelper.serviceNotification(context, text, connected = true),
            )
        } catch (_: SecurityException) {
        }
    }
}