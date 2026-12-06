package app.tradecortex.data

import android.content.Context
import androidx.core.content.edit

/**
 * Small per-device settings (SharedPreferences, excluded from backups by the manifest): the session
 * token, the language, notifications and the last event the phone has seen.
 */
class Settings(context: Context) : TokenStore {
    private val prefs = context.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    override var sessionToken: String?
        get() = prefs.getString(KEY_TOKEN, null)
        set(value) = prefs.edit(commit = true) {
            if (value == null) remove(KEY_TOKEN).remove(KEY_LAST_EVENT) else putString(KEY_TOKEN, value)
        }

    /** App language as a BCP 47 tag (`en`, `sr-Latn`), or empty for the system language. */
    var language: String
        get() = prefs.getString(KEY_LANGUAGE, "").orEmpty()
        set(value) = prefs.edit(commit = true) { putString(KEY_LANGUAGE, value).putBoolean(KEY_LANGUAGE_CHOSEN, true) }

    val languageChosen: Boolean get() = prefs.getBoolean(KEY_LANGUAGE_CHOSEN, false)

    var notifyTrades: Boolean
        get() = prefs.getBoolean(KEY_NOTIFY_TRADES, true)
        set(value) = prefs.edit { putBoolean(KEY_NOTIFY_TRADES, value) }

    var notifyAgent: Boolean
        get() = prefs.getBoolean(KEY_NOTIFY_AGENT, true)
        set(value) = prefs.edit { putBoolean(KEY_NOTIFY_AGENT, value) }

    /** The notification permission is asked for once, on the first visit to the main screen. */
    var notificationsAsked: Boolean
        get() = prefs.getBoolean(KEY_NOTIFICATIONS_ASKED, false)
        set(value) = prefs.edit { putBoolean(KEY_NOTIFICATIONS_ASKED, value) }

    /** Id of the newest event already shown (or skipped), 0 before the first check. */
    var lastEventId: Long
        get() = prefs.getLong(KEY_LAST_EVENT, 0L)
        set(value) = prefs.edit { putLong(KEY_LAST_EVENT, value) }

    companion object {
        private const val FILE = "settings"
        private const val KEY_TOKEN = "sessionToken"
        private const val KEY_LANGUAGE = "language"
        private const val KEY_LANGUAGE_CHOSEN = "languageChosen"
        private const val KEY_NOTIFY_TRADES = "notifyTrades"
        private const val KEY_NOTIFY_AGENT = "notifyAgent"
        private const val KEY_LAST_EVENT = "lastEventId"
        private const val KEY_NOTIFICATIONS_ASKED = "notificationsAsked"

        /** Reads only the language, before the app is set up (from attachBaseContext). */
        fun language(context: Context): String =
            context.getSharedPreferences(FILE, Context.MODE_PRIVATE).getString(KEY_LANGUAGE, "").orEmpty()
    }
}
