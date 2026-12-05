package me.jegxiao.lanlink.widget

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import me.jegxiao.lanlink.R
import me.jegxiao.lanlink.clip.SendClipActivity

class SendClipWidget : AppWidgetProvider() {
    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray,
    ) {
        val views = RemoteViews(context.packageName, R.layout.widget_send_clip)
        views.setImageViewResource(R.id.widgetImage, R.drawable.widget_square)
        val intent = Intent(context, SendClipActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
        val pending = PendingIntent.getActivity(
            context,
            0,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        // Bind every clickable child too; some launchers do not bubble child
        // clicks up to the root RemoteViews container.
        views.setOnClickPendingIntent(R.id.widgetRoot, pending)
        views.setOnClickPendingIntent(R.id.widgetImage, pending)
        appWidgetIds.forEach { appWidgetManager.updateAppWidget(it, views) }
    }

    companion object {
        /** Refresh existing widgets after an app update so their PendingIntent
         *  points at the current SendClipActivity instead of a stale target. */
        fun refreshAll(context: Context) {
            val manager = AppWidgetManager.getInstance(context)
            val ids = manager.getAppWidgetIds(
                ComponentName(context, SendClipWidget::class.java)
            )
            if (ids.isNotEmpty()) {
                val intent = Intent(context, SendClipWidget::class.java).apply {
                    action = AppWidgetManager.ACTION_APPWIDGET_UPDATE
                    putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids)
                }
                context.sendBroadcast(intent)
            }
        }
    }
}