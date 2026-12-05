package me.jegxiao.lanlink.service

import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import me.jegxiao.lanlink.LanLinkApp
import me.jegxiao.lanlink.data.ConfigStore
import me.jegxiao.lanlink.net.ConnState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch

class LanLinkService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private lateinit var app: LanLinkApp
    private var collecting = false

    override fun onCreate() {
        super.onCreate()
        app = application as LanLinkApp
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!ConfigStore(this).isEnabled()) {
            stopSelf()
            return START_NOT_STICKY
        }
        val notification = NotificationHelper.serviceNotification(
            this, "正在连接电脑…", connected = false
        )
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                NotificationHelper.SERVICE_NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
            )
        } else {
            startForeground(NotificationHelper.SERVICE_NOTIFICATION_ID, notification)
        }

        app.graph.client.start()

        if (!collecting) {
            collecting = true
            scope.launch {
                app.graph.client.state.collectLatest { state ->
                    updateNotification(state)
                }
            }
            scope.launch {
                app.graph.client.pcName.collectLatest {
                    updateNotification(app.graph.client.state.value)
                }
            }
        }
        return START_STICKY
    }

    private fun statusText(state: ConnState): String {
        val name = app.graph.client.pcName.value
        return when (state) {
            ConnState.CONNECTED -> "已连接${if (name.isNotBlank()) " · $name" else ""}"
            ConnState.CONNECTING -> "正在连接…"
            ConnState.NOT_PAIRED -> "未配对，打开 App 扫码"
            ConnState.DISCONNECTED -> "已断开，正在重连…"
            ConnState.IDLE -> "已停止"
        }
    }

    private fun updateNotification(state: ConnState) {
        val notification = NotificationHelper.serviceNotification(
            this, statusText(state), connected = state == ConnState.CONNECTED
        )
        try {
            NotificationManagerCompat.from(this)
                .notify(NotificationHelper.SERVICE_NOTIFICATION_ID, notification)
        } catch (_: SecurityException) {
        }
    }

    override fun onDestroy() {
        app.graph.client.stop(
            if (ConfigStore(this).isEnabled()) "已停止" else "已关闭"
        )
        scope.cancel()
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    companion object {
        fun start(context: Context) {
            if (!ConfigStore(context).isEnabled()) return
            ContextCompat.startForegroundService(
                context,
                Intent(context, LanLinkService::class.java),
            )
        }
    }
}