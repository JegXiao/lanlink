package me.jegxiao.lanlink.clip

import android.app.Activity
import android.os.Bundle
import android.widget.FrameLayout
import android.widget.Toast
import me.jegxiao.lanlink.LanLinkApp
import me.jegxiao.lanlink.data.ConfigStore
import me.jegxiao.lanlink.net.ConnState
import me.jegxiao.lanlink.service.LanLinkService
import me.jegxiao.lanlink.util.ClipboardUtil

/**
 * A transparent, no-history activity whose only job is to gain window focus,
 * read the clipboard (Android 10+ only allows focused apps), send it, and finish.
 * It waits briefly for the foreground service to reconnect if it was killed.
 */
class SendClipActivity : Activity() {
    private var handled = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(FrameLayout(this))
        if (!ConfigStore(this).isEnabled()) {
            handled = true
            Toast.makeText(this, "LanLink 已关闭，请先在 App 设置中开启", Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        LanLinkService.start(this)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus || handled) return
        handled = true
        trySend(0)
    }

    private fun trySend(attempt: Int) {
        val client = (application as LanLinkApp).graph.client
        if (client.state.value != ConnState.CONNECTED && attempt < 12) {
            window.decorView.postDelayed({ trySend(attempt + 1) }, 250)
            return
        }
        val text = ClipboardUtil.read(this)
        if (text.isNullOrEmpty()) {
            Toast.makeText(this, "剪贴板没有文字", Toast.LENGTH_SHORT).show()
        } else {
            client.sendClip(text)
        }
        finish()
    }
}