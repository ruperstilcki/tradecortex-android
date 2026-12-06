package app.tradecortex.notify

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import app.tradecortex.MainActivity
import app.tradecortex.R
import app.tradecortex.data.Event
import app.tradecortex.ui.common.Format
import app.tradecortex.ui.common.Labels
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.longOrNull

/** Trade and agent notifications built from server events (SPEC §13). */
object Notifications {
    const val CHANNEL_TRADES = "trades"
    const val CHANNEL_AGENT = "agent"

    fun createChannels(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_TRADES, context.getString(R.string.channel_trades), NotificationManager.IMPORTANCE_DEFAULT)
                .apply { description = context.getString(R.string.channel_trades_desc) },
        )
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_AGENT, context.getString(R.string.channel_agent), NotificationManager.IMPORTANCE_HIGH)
                .apply { description = context.getString(R.string.channel_agent_desc) },
        )
    }

    fun canPost(context: Context): Boolean =
        (Build.VERSION.SDK_INT < 33 ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
            NotificationManagerCompat.from(context).areNotificationsEnabled()

    /** Shows one event; returns false for kinds the user turned off or does not need to see. */
    fun show(context: Context, event: Event, trades: Boolean, agent: Boolean): Boolean {
        val (channel, title, text) = content(context, event) ?: return false
        if (channel == CHANNEL_TRADES && !trades) return false
        if (channel == CHANNEL_AGENT && !agent) return false
        if (!canPost(context)) return false
        val open = PendingIntent.getActivity(
            context, 0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val notification = NotificationCompat.Builder(context, channel)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setWhen(event.createdAt)
            .setShowWhen(true)
            .setAutoCancel(true)
            .setContentIntent(open)
            .build()
        try {
            NotificationManagerCompat.from(context).notify(event.id.toInt(), notification)
        } catch (e: SecurityException) {
            return false
        }
        return true
    }

    private fun content(context: Context, event: Event): Triple<String, String, String>? {
        val d = event.data
        fun str(key: String) = d[key]?.jsonPrimitive?.content
        fun num(key: String) = d[key]?.jsonPrimitive?.doubleOrNull
        fun long(key: String) = d[key]?.jsonPrimitive?.longOrNull
        return when (event.kind) {
            "trade" -> {
                val symbol = str("symbol") ?: return null
                val price = num("price") ?: return null
                if (str("side") == "buy") {
                    Triple(
                        CHANNEL_TRADES,
                        context.getString(R.string.notif_buy_title, symbol),
                        context.getString(R.string.notif_buy_text, Format.qty(num("qty") ?: 0.0), Format.price(price)),
                    )
                } else {
                    val pnl = num("pnl") ?: 0.0
                    Triple(
                        CHANNEL_TRADES,
                        context.getString(R.string.notif_sell_title, symbol),
                        context.getString(
                            R.string.notif_sell_text,
                            Format.price(price),
                            Format.signed(pnl),
                            context.getString(Labels.exitReason(str("reason"))),
                        ),
                    )
                }
            }
            "agent_stopped" -> Triple(
                CHANNEL_AGENT,
                context.getString(R.string.notif_agent_stopped_title),
                context.getString(R.string.notif_agent_stopped_text),
            )
            "daily_loss_pause" -> Triple(
                CHANNEL_AGENT,
                context.getString(R.string.notif_daily_loss_title),
                context.getString(R.string.notif_daily_loss_text, long("until")?.let(Format::dateTime) ?: "—"),
            )
            "llm_unavailable" -> Triple(
                CHANNEL_AGENT,
                context.getString(R.string.notif_llm_title),
                context.getString(R.string.notif_llm_text, long("until")?.let(Format::dateTime) ?: "—"),
            )
            else -> null
        }
    }
}
