package app.tradecortex.ui.common

import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import java.util.Locale

class FormatTest {
    private val original = Locale.getDefault()

    @Before
    fun setUp() = Locale.setDefault(Locale.US)

    @After
    fun tearDown() = Locale.setDefault(original)

    @Test
    fun money() {
        assertEquals("10,250.50 USDT", Format.money(10_250.5, "USDT"))
        assertEquals("−12.30 USD", Format.money(-12.3, "USD"))
        assertEquals("+5.00 USDT", Format.money(5.0, "USDT", signed = true))
    }

    @Test
    fun pricesGetTheDecimalsTheyNeed() {
        assertEquals("64,000.00", Format.price(64_000.0))
        assertEquals("1.2346", Format.price(1.23456))
        assertEquals("0.00001234", Format.price(0.00001234))
    }

    @Test
    fun percentAndProbability() {
        assertEquals("+1.23\u00A0%", Format.pct(0.0123, signed = true))
        assertEquals("−0.50\u00A0%", Format.pct(-0.005))
        assertEquals("61\u00A0%", Format.prob(0.613))
    }
}
