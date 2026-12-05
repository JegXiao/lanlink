package me.jegxiao.lanlink.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import me.jegxiao.lanlink.MainActivity
import me.jegxiao.lanlink.R

object NotificationHelper {
    const val CHANNEL_CONNECTED = "lanlink_connected"
    const val CHANNEL_CONNECTING = "lanlink_connecting"
    const val CHANNEL_FILES = "lanlink_files"
    const val SERVICE_NOTIFICATION_ID = 100
    const val ACTION_RESTORE = "me.jegxiao.lanlink.RESTORE_CONNECTED_NOTIFICATION"

    fun createChannels(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        val connected = NotificationChannel(
            CHANNEL_CONNECTED, "已连接", NotificationManager.IMPORTANCE_LOW
        ).apply { description = "与电脑保持连接时显示" }
        val connecting = NotificationChannel(
            CHANNEL_CONNECTING, "连接中", NotificationManager.IMPORTANCE_LOW
        ).apply { description = "正在连接或等待重连时显示" }
        manager.createNotificationChannel(connected)
        manager.createNotificationChannel(connecting)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_FILES, "文件传输", NotificationManager.IMPORTANCE_DEFAULT)
        )
        // Migrate away from the old single "连接状态" channel.
        manager.deleteNotificationChannel("lanlink_service")
    }

    fun serviceNotification(context: Context, text: String, connected: Boolean): Notification {
        val channel = if (connected) CHANNEL_CONNECTED else CHANNEL_CONNECTING
        val title = if (connected) "LanLink · 已连接" else "LanLink · 连接中"
        val intent = Intent(context, MainActivity::class.java)
        val pending = PendingIntent.getActivity(
            context, 0, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val builder = NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.drawable.ic_shortcut)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setAutoCancel(false)
            .setOnlyAlertOnce(true)
            .setContentIntent(pending)
            .setPriority(NotificationCompat.PRIORITY_LOW)
        if (connected) {
            // When the user swipes the ongoing notification away (allowed by
            // some Android 14/OEM builds), immediately restore it.
            val restore = PendingIntent.getBroadcast(
                context,
                2,
                Intent(context, NotificationDeleteReceiver::class.java)
                    .setAction(ACTION_RESTORE),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            builder.setDeleteIntent(restore)
        }
        val notification = builder.build()
        if (connected) {
            // Ongoing + no-clear: cannot be swiped away or cleared with "clear all".
            notification.flags = notification.flags or Notification.FLAG_NO_CLEAR
        }
        return notification
    }

    fun notifyTransfer(context: Context, id: Int, title: String, text: String) {
        val intent = Intent(context, MainActivity::class.java)
        val pending = PendingIntent.getActivity(
            context, id, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(context, CHANNEL_FILES)
            .setSmallIcon(R.drawable.ic_shortcut)
            .setContentTitle(title)
            .setContentText(text)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(id, notification)
        } catch (_: SecurityException) {
        }
    }

    fun notifyFile(context: Context, name: String, uri: Uri) {
        val mime = context.contentResolver.getType(uri) ?: "application/octet-stream"
        val intent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, mime)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        val pending = PendingIntent.getActivity(
            context, name.hashCode(), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        val notification = NotificationCompat.Builder(context, CHANNEL_FILES)
            .setSmallIcon(R.drawable.ic_shortcut)
            .setContentTitle("已接收文件")
            .setContentText(name)
            .setAutoCancel(true)
            .setContentIntent(pending)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(name.hashCode(), notification)
        } catch (_: SecurityException) {
        }
    }
}