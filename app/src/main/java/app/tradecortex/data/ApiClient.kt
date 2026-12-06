package app.tradecortex.data

import io.ktor.client.HttpClient
import io.ktor.client.call.body
import io.ktor.client.engine.HttpClientEngine
import io.ktor.client.engine.okhttp.OkHttp
import io.ktor.client.plugins.HttpTimeout
import io.ktor.client.plugins.contentnegotiation.ContentNegotiation
import io.ktor.client.plugins.defaultRequest
import io.ktor.client.request.HttpRequestBuilder
import io.ktor.client.request.bearerAuth
import io.ktor.client.request.delete
import io.ktor.client.request.get
import io.ktor.client.request.post
import io.ktor.client.request.put
import io.ktor.client.request.setBody
import io.ktor.client.statement.HttpResponse
import io.ktor.client.statement.bodyAsText
import io.ktor.http.ContentType
import io.ktor.http.contentType
import io.ktor.http.isSuccess
import io.ktor.serialization.kotlinx.json.json
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import java.io.IOException

/** Where the session token lives ([Settings] on the phone, a plain field in tests). */
interface TokenStore {
    var sessionToken: String?
}

/** An error from the server (`{"error": code, "message": …}`) or the network (status 0, code `network`). */
class ApiException(val status: Int, val code: String, override val message: String) : Exception(message)

@Serializable
private data class ErrorBody(val error: String = "", val message: String = "")

val ApiJson = Json {
    ignoreUnknownKeys = true
    explicitNulls = false // unset optional fields are left out, so partial updates change only what is sent
    encodeDefaults = true
    coerceInputValues = true
}

/**
 * The TradeCortex server API (SPEC §11). Keeps the session token; a 401 signs the phone out.
 */
class ApiClient(
    private val baseUrl: String,
    private val store: TokenStore,
    engine: HttpClientEngine? = null,
) {
    val configured: Boolean get() = baseUrl.isNotBlank()

    private val signedInState = MutableStateFlow(store.sessionToken != null)
    val signedIn: StateFlow<Boolean> = signedInState.asStateFlow()

    val http: HttpClient = (if (engine != null) HttpClient(engine) { setup() } else HttpClient(OkHttp) { setup() })

    private fun io.ktor.client.HttpClientConfig<*>.setup() {
        expectSuccess = false
        install(ContentNegotiation) { json(ApiJson) }
        install(HttpTimeout) {
            requestTimeoutMillis = 30_000
            connectTimeoutMillis = 15_000
        }
        defaultRequest { url(baseUrl.trimEnd('/') + "/") }
    }

    fun setToken(token: String?) {
        store.sessionToken = token
        signedInState.value = token != null
    }

    val token: String? get() = store.sessionToken

    suspend inline fun <reified T> get(path: String, crossinline block: HttpRequestBuilder.() -> Unit = {}): T =
        call { http.get(path.trimStart('/')) { auth(); block() } }.body()

    /** Body and response types are inferred: `val me: Me = api.post("v1/…", OnboardingRequest(…))`. */
    suspend inline fun <reified B : Any, reified T> post(path: String, body: B): T =
        call {
            http.post(path.trimStart('/')) {
                auth()
                contentType(ContentType.Application.Json)
                setBody(body)
            }
        }.body()

    suspend inline fun <reified T> post(path: String): T = post(path, EmptyBody)

    suspend inline fun <reified B : Any, reified T> put(path: String, body: B): T =
        call {
            http.put(path.trimStart('/')) {
                auth()
                contentType(ContentType.Application.Json)
                setBody(body)
            }
        }.body()

    suspend inline fun <reified T> delete(path: String): T =
        call { http.delete(path.trimStart('/')) { auth() } }.body()

    fun HttpRequestBuilder.auth() {
        token?.let { bearerAuth(it) }
    }

    suspend fun call(request: suspend () -> HttpResponse): HttpResponse {
        if (!configured) throw ApiException(0, "not_configured", "server address is missing")
        val response = try {
            request()
        } catch (e: CancellationException) {
            throw e
        } catch (e: IOException) {
            throw ApiException(0, "network", e.message ?: "network error")
        }
        if (response.status.isSuccess()) return response
        val text = runCatching { response.bodyAsText() }.getOrDefault("")
        val err = runCatching { ApiJson.decodeFromString(ErrorBody.serializer(), text) }.getOrNull()
        val code = err?.error?.takeIf { it.isNotEmpty() } ?: "http_${response.status.value}"
        if (response.status.value == 401 && token != null) setToken(null)
        throw ApiException(response.status.value, code, err?.message ?: text.take(200))
    }
}

@Serializable
data object EmptyBody
