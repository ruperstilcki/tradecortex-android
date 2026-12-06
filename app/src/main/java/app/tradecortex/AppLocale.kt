package app.tradecortex

import android.app.Activity
import android.app.LocaleManager
import android.content.Context
import android.content.res.Configuration
import android.os.Build
import android.os.LocaleList
import app.tradecortex.data.Settings
import java.util.Locale

/**
 * App language: English or Serbian Latin (`sr-Latn`), or the system's. Android 13+ keeps it as the
 * per-app language; older versions get it by wrapping the activity's context.
 */
object AppLocale {
    const val SYSTEM = ""
    val choices = listOf(SYSTEM, "en", "sr-Latn")

    fun wrap(base: Context): Context {
        if (Build.VERSION.SDK_INT >= 33) return base
        val tag = Settings.language(base).ifEmpty { return base }
        val config = Configuration(base.resources.configuration)
        config.setLocales(LocaleList(Locale.forLanguageTag(tag)))
        return base.createConfigurationContext(config)
    }

    fun current(context: Context): String =
        if (Build.VERSION.SDK_INT >= 33) {
            context.getSystemService(LocaleManager::class.java).applicationLocales.toLanguageTags()
                .let { tags -> choices.firstOrNull { it.isNotEmpty() && tags.equals(it, ignoreCase = true) } ?: tags }
        } else {
            Settings.language(context)
        }

    /** The language the agent writes its reasons in (server setting): `sr` or `en`. */
    fun serverLanguage(context: Context): String {
        val tag = current(context).ifEmpty { Locale.getDefault().toLanguageTag() }
        return if (tag.startsWith("sr") || tag.startsWith("hr") || tag.startsWith("bs")) "sr" else "en"
    }

    fun set(activity: Activity, settings: Settings, tag: String) {
        settings.language = tag
        if (Build.VERSION.SDK_INT >= 33) {
            activity.getSystemService(LocaleManager::class.java).applicationLocales =
                if (tag.isEmpty()) LocaleList.getEmptyLocaleList() else LocaleList.forLanguageTags(tag)
        } else {
            activity.recreate()
        }
    }

    /** First run on a phone set to Serbian (or a close language): pick Serbian Latin once. */
    fun applyFirstRunDefault(context: Context, settings: Settings) {
        if (settings.languageChosen) return
        val system = Locale.getDefault().language
        if (system in setOf("sr", "hr", "bs", "sh")) {
            settings.language = "sr-Latn"
            if (Build.VERSION.SDK_INT >= 33) {
                context.getSystemService(LocaleManager::class.java).applicationLocales = LocaleList.forLanguageTags("sr-Latn")
            }
        } else {
            settings.language = SYSTEM
        }
    }
}
