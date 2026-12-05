package me.jegxiao.lanlink.share

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.FrameLayout
import android.widget.Toast
import me.jegxiao.lanlink.LanLinkApp
import me.jegxiao.lanlink.MainActivity
import me.jegxiao.lanlink.data.ConfigStore
import me.jegxiao.lanlink.net.ConnState
import me.jegxiao.lanlink.service.LanLinkService

class ShareReceiverActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(FrameLayout(this))
        if (!ConfigStore(this).isEnabled()) {
            Toast.makeText(this, "LanLink 已关闭，请先在 App 设置中开启", Toast.LENGTH_LONG).show()
            finish()
            return
        }
        try {
            LanLinkService.start(this)
        } catch (_: Exception) {
        }

        val client = (application as LanLinkApp).graph.client
        if (!client.currentSettings().paired) {
            Toast.makeText(this, "请先打开 LanLink 完成配对", Toast.LENGTH_LONG).show()
            startActivity(Intent(this, MainActivity::class.java))
            finish()
            return
        }

        try {
            when (intent?.action) {
                Intent.ACTION_SEND -> {
                    val text = intent.getStringExtra(Intent.EXTRA_TEXT)
                    if (!text.isNullOrBlank()) {
                        if (client.state.value == ConnState.CONNECTED) {
                            client.sendClip(text)
                            Toast.makeText(this, "已发送到电脑", Toast.LENGTH_SHORT).show()
                        } else {
                            Toast.makeText(
                                this, "未连接电脑，请先打开 LanLink", Toast.LENGTH_LONG
                            ).show()
                        }
                    } else {
                        @Suppress("DEPRECATION")
                        val uri: Uri? = intent.getParcelableExtra(Intent.EXTRA_STREAM)
                        if (uri != null) {
                            Toast.makeText(
                                this, "正在发送到电脑…", Toast.LENGTH_SHORT
                            ).show()
                            client.uploadUri(uri)
                        } else {
                            Toast.makeText(this, "没有可发送的内容", Toast.LENGTH_SHORT).show()
                        }
                    }
                }

                Intent.ACTION_SEND_MULTIPLE -> {
                    @Suppress("DEPRECATION")
                    val uris: List<Uri> =
                        intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM) ?: emptyList()
                    if (uris.isEmpty()) {
                        Toast.makeText(this, "没有可发送的文件", Toast.LENGTH_SHORT).show()
                    } else {
                        Toast.makeText(
                            this, "正在发送 ${uris.size} 个文件…", Toast.LENGTH_SHORT
                        ).show()
                        uris.forEach { client.uploadUri(it) }
                    }
                }

                else -> Toast.makeText(this, "不支持的操作", Toast.LENGTH_SHORT).show()
            }
        } catch (_: Exception) {
            Toast.makeText(this, "分享失败，请打开 LanLink 重试", Toast.LENGTH_LONG).show()
        }
        finish()
    }
}