package me.jegxiao.lanlink.tile

import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import android.service.quicksettings.TileService
import me.jegxiao.lanlink.clip.SendClipActivity

/**
 * Click: launch the transparent SendClipActivity, which reads the clipboard
 * and sends it without opening the main UI.
 * Long-press: SystemUI launches MainActivity through the
 * ACTION_QS_TILE_PREFERENCES intent filter declared in the manifest.
 */
class SendClipTileService : TileService() {
    override fun onStartListening() {
        super.onStartListening()
        if (Build.VERSION.SDK_INT >= 33) {
            val intent = Intent(this, SendClipActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            val pending = PendingIntent.getActivity(
                this,
                0,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            qsTile?.setActivityLaunchForClick(pending)
            qsTile?.updateTile()
        }
    }

    override fun onClick() {
        super.onClick()
        if (Build.VERSION.SDK_INT < 33) {
            val intent = Intent(this, SendClipActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            @Suppress("DEPRECATION")
            startActivityAndCollapse(intent)
        }
    }
}