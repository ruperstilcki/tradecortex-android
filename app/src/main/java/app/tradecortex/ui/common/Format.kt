package app.tradecortex.ui.common

import android.icu.text.DateFormat
import android.icu.text.DisplayContext
import android.icu.text.RelativeDateTimeFormatter
import android.icu.util.ULocale
import java.text.NumberFormat
import java.util.Date
import java.util.Locale
import kotlin.math.abs

/** Number and time formatting shared by screens and notifications. */
object Format {

    private fun number(decimals: Int): NumberFormat = NumberFormat.getNumberInstance(Locale.getDefault()).apply {
        minimumFractionDigits = decimals
        maximumFractionDigits = decimals
    }

    /** An amount in the quote currency: `10,250.00 USDT`. */
    fun money(value: Double, quote: String, signed: Boolean = false): String {
        val text = number(2).format(abs(value))
        val sign = when {
            value < 0 -> "−"
            signed && value > 0 -> "+"
            else -> ""
        }
        return "$sign$text $quote"
    }

    /** A coin price with as many decimals as it needs (0.000123, 1.2345, 64,000.00). */
    fun price(value: Double): String = number(priceDecimals(value)).format(value)

    fun priceDecimals(value: Double): Int = when {
        abs(value) >= 1000 -> 2
        abs(value) >= 1 -> 4
        abs(value) >= 0.01 -> 5
        else -> 8
    }

    fun qty(value: Double): String {
        val nf = NumberFormat.getNumberInstance(Locale.getDefault())
        nf.maximumFractionDigits = 8
        return nf.format(value)
    }

    /** A fraction as a percentage: 0.0123 → `+1.23 %`. */
    fun pct(fraction: Double, signed: Boolean = false, decimals: Int = 2): String {
        val text = number(decimals).format(abs(fraction * 100))
        val sign = when {
            fraction < 0 -> "−"
            signed && fraction > 0 -> "+"
            else -> ""
        }
        return "$sign$text\u00A0%"
    }

    /** A probability: 0.613 → `61 %`. */
    fun prob(p: Double): String = "${(p * 100).toInt()}\u00A0%"

    fun signed(value: Double, decimals: Int = 2): String {
        val text = number(decimals).format(abs(value))
        return when {
            value < 0 -> "−$text"
            value > 0 -> "+$text"
            else -> text
        }
    }

    /** `Dec 7, 14:05` in the app's language (ICU, so no Context is needed; works in the worker too). */
    fun dateTime(ms: Long): String =
        DateFormat.getInstanceForSkeleton("MMMdjmm", Locale.getDefault()).format(Date(ms))

    fun time(ms: Long): String = DateFormat.getInstanceForSkeleton("jmm", Locale.getDefault()).format(Date(ms))

    /** `5 min ago`, `in 2 hr`, in the app's language. */
    fun relative(ms: Long, now: Long = System.currentTimeMillis()): String {
        val f = RelativeDateTimeFormatter.getInstance(
            ULocale.forLocale(Locale.getDefault()), null, RelativeDateTimeFormatter.Style.SHORT, DisplayContext.CAPITALIZATION_NONE,
        )
        val diff = abs(now - ms)
        val direction = if (now >= ms) RelativeDateTimeFormatter.Direction.LAST else RelativeDateTimeFormatter.Direction.NEXT
        return when {
            diff < MINUTE -> f.format(RelativeDateTimeFormatter.Direction.PLAIN, RelativeDateTimeFormatter.AbsoluteUnit.NOW)
            diff < HOUR -> f.format((diff / MINUTE).toDouble(), direction, RelativeDateTimeFormatter.RelativeUnit.MINUTES)
            diff < DAY -> f.format((diff / HOUR).toDouble(), direction, RelativeDateTimeFormatter.RelativeUnit.HOURS)
            else -> f.format((diff / DAY).toDouble(), direction, RelativeDateTimeFormatter.RelativeUnit.DAYS)
        }
    }

    private const val MINUTE = 60_000L
    private const val HOUR = 60 * MINUTE
    private const val DAY = 24 * HOUR
}
