package com.lanlink.app

import android.app.Application
import android.content.Context
import com.lanlink.app.data.ConfigStore
import com.lanlink.app.net.LanLinkClient
import com.lanlink.app.service.NotificationHelper
import com.lanlink.app.widget.SendClipWidget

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