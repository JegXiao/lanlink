package me.jegxiao.lanlink

import android.app.Application
import android.content.Context
import me.jegxiao.lanlink.data.ConfigStore
import me.jegxiao.lanlink.net.LanLinkClient
import me.jegxiao.lanlink.service.NotificationHelper
import me.jegxiao.lanlink.widget.SendClipWidget

class AppGraph(context: Context) {
    val store = ConfigStore(context)
    val client = LanLinkClient(context, store)
}

class LanLinkApp : Application() {
    lateinit var graph: AppGraph
        private set

    override fun onCreate() {
        super.onCreate()
        graph = AppGraph(this)
        NotificationHelper.createChannels(this)
        SendClipWidget.refreshAll(this)
    }
}