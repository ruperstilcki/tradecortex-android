package app.tradecortex.data

import io.ktor.client.engine.mock.MockEngine
import io.ktor.client.engine.mock.respond
import io.ktor.client.engine.mock.toByteArray
import io.ktor.http.HttpHeaders
import io.ktor.http.HttpStatusCode
import io.ktor.http.headersOf
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.IOException

class ApiClientTest {

    private class MemoryStore(override var sessionToken: String?) : TokenStore

    private val json = headersOf(HttpHeaders.ContentType, "application/json")

    @Test
    fun sendsTheTokenAndOnlyTheFieldsThatChange() = runTest {
        var body = ""
        var auth: String? = null
        var url = ""
        val api = ApiClient("https://api.example.com", MemoryStore("tok"), MockEngine { request ->
            body = String(request.body.toByteArray())
            auth = request.headers[HttpHeaders.Authorization]
            url = request.url.toString()
            respond(SETTINGS, HttpStatusCode.OK, json)
        })
        val settings = TradingRepository(api).updateSettings(SettingsUpdate(plan = "day", trailingStop = false))
        assertEquals("""{"plan":"day","trailingStop":false}""", body)
        assertEquals("Bearer tok", auth)
        assertEquals("https://api.example.com/v1/settings", url)
        assertEquals("week", settings.plan)
        assertEquals("running", settings.agent.status)
    }

    @Test
    fun serverErrorsKeepTheirCode() = runTest {
        val api = ApiClient("https://api.example.com", MemoryStore("tok"), MockEngine {
            respond("""{"error":"positions_open","message":"close the open positions first"}""", HttpStatusCode.Conflict, json)
        })
        try {
            TradingRepository(api).switchExchange("kraken", closePositions = false)
            fail("expected an error")
        } catch (e: ApiException) {
            assertEquals(409, e.status)
            assertEquals("positions_open", e.code)
        }
    }

    @Test
    fun unauthorizedSignsThePhoneOut() = runTest {
        val store = MemoryStore("old")
        val api = ApiClient("https://api.example.com", store, MockEngine {
            respond("""{"error":"unauthorized","message":"session expired"}""", HttpStatusCode.Unauthorized, json)
        })
        assertTrue(api.signedIn.value)
        runCatching { TradingRepository(api).portfolio() }
        assertNull(store.sessionToken)
        assertFalse(api.signedIn.value)
    }

    @Test
    fun networkFailuresHaveTheirOwnCode() = runTest {
        val api = ApiClient("https://api.example.com", MemoryStore("tok"), MockEngine { throw IOException("offline") })
        try {
            TradingRepository(api).portfolio()
            fail("expected an error")
        } catch (e: ApiException) {
            assertEquals(0, e.status)
            assertEquals("network", e.code)
        }
    }

    @Test
    fun parsesPagesWithUnknownFields() = runTest {
        val api = ApiClient("https://api.example.com", MemoryStore("tok"), MockEngine { request ->
            assertEquals("123", request.url.parameters["before"])
            respond(
                """{"items":[{"id":7,"symbol":"ETH/USDT","action":"buy","status":"executed","p":0.61,"pBreakeven":0.36,
                   "features":{"news":0.9,"trend":-0.2},"news":[{"id":1,"title":"Big news","url":null}],"newField":1,
                   "createdAt":1796000000000}]}""",
                HttpStatusCode.OK, json,
            )
        })
        val d = TradingRepository(api).decisions(before = 123).single()
        assertEquals("executed", d.status)
        assertEquals(0.61, d.p!!, 1e-9)
        assertEquals("Big news", d.news.single().title)
    }

    @Test
    fun withoutAddressNothingIsSent() = runTest {
        val api = ApiClient("", MemoryStore(null), MockEngine { error("must not be called") })
        try {
            TradingRepository(api).refreshConfig()
            fail("expected an error")
        } catch (e: ApiException) {
            assertEquals("not_configured", e.code)
        }
    }

    companion object {
        private const val SETTINGS = """{"exchangeId":"binance","plan":"week","riskProfile":"moderate",
            "risk":{"riskPerTrade":0.01,"maxPosition":0.2,"maxOpenPositions":5,"minEdge":0.03,"dailyLossLimit":0.03,
            "maxDrawdown":0.15,"maxExposure":0.6},"symbols":["BTC","ETH"],"language":"en","bnbDiscount":false,
            "trailingStop":false,"entryRequiresNews":true,"allowEntriesWithoutLlm":false,
            "agent":{"enabled":true,"status":"running","stopReason":null,"pausedUntil":null,"llmUnavailableUntil":null,
            "nextRunAt":1796000000000,"lastRunAt":null}}"""
    }
}
