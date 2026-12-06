import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

// Version name: `appVersion` in gradle.properties, changed by hand when a release gets a new label.
val appVersion: String = providers.gradleProperty("appVersion").get()
require(Regex("""\d{1,2}\.\d{1,2}\.\d{1,2}""").matches(appVersion)) {
    "appVersion must look like 1.2.3 (each part 0-99), got '$appVersion'"
}

// Every Play upload needs a higher version code. CI passes the commit count of main
// (-PappVersionCode=…, .github/workflows/play.yml); local builds keep 1, the code of the first,
// manual upload.
val appVersionCode: Int = providers.gradleProperty("appVersionCode").orNull
    ?.let { requireNotNull(it.toIntOrNull()) { "appVersionCode must be a number, got '$it'" } }
    ?: 1

// Upload-key signing for release builds: keystore.properties next to this project (kept out of
// git), or SIGNING_* environment variables on CI. Without either, release builds are unsigned.
val keystoreProperties = Properties().apply {
    val file = rootProject.file("keystore.properties")
    if (file.isFile) file.inputStream().use { load(it) }
}
fun signingValue(key: String, env: String): String? =
    keystoreProperties.getProperty(key) ?: providers.environmentVariable(env).orNull

// Server and sign-in config (SPEC §13): local.properties (not in git), or environment variables on
// CI. A build without the server address shows a "not configured" screen instead of crashing.
val localProps = Properties().apply {
    val file = rootProject.file("local.properties")
    if (file.isFile) file.inputStream().use { load(it) }
}
fun config(key: String, env: String): String =
    localProps.getProperty(key)?.trim()?.takeIf { it.isNotEmpty() }
        ?: providers.environmentVariable(env).orNull.orEmpty()

android {
    namespace = "app.tradecortex"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "app.tradecortex"
        minSdk = 26
        targetSdk = 37
        versionCode = appVersionCode
        versionName = appVersion

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        buildConfigField("String", "API_BASE_URL", "\"${config("api.baseUrl", "API_BASE_URL").trimEnd('/')}\"")
        buildConfigField("String", "GOOGLE_WEB_CLIENT_ID", "\"${config("google.webClientId", "GOOGLE_WEB_CLIENT_ID")}\"")
        buildConfigField("String", "LEGAL_BASE_URL", "\"${config("legal.baseUrl", "LEGAL_BASE_URL").ifEmpty { "https://ruperstilcki.github.io/tradecortex-android/play/site" }}\"")
    }

    androidResources {
        // Per-app language in Android 13+ settings: English and Serbian Latin.
        generateLocaleConfig = true
        // Only the app's languages, so library strings in other languages don't mix in.
        localeFilters += listOf("en", "b+sr+Latn")
    }

    bundle {
        // Languages can be switched inside the app, so every language must be in the base APK.
        language { enableSplit = false }
    }

    signingConfigs {
        create("release") {
            signingValue("storeFile", "SIGNING_STORE_FILE")?.let { path ->
                storeFile = rootProject.file(path)
                storePassword = signingValue("storePassword", "SIGNING_STORE_PASSWORD")
                keyAlias = signingValue("keyAlias", "SIGNING_KEY_ALIAS")
                keyPassword = signingValue("keyPassword", "SIGNING_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            signingConfig = signingConfigs.getByName("release").takeIf { it.storeFile != null }
            // Whole-app R8 shrinking. Library keep rules plus app/proguard-rules.pro.
            optimization {
                enable = true
            }
            proguardFiles("proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.androidx.work.runtime)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)

    implementation(libs.ktor.client.core)
    implementation(libs.ktor.client.okhttp)
    implementation(libs.ktor.client.content.negotiation)
    implementation(libs.ktor.serialization.kotlinx.json)
    implementation(libs.credentials)
    implementation(libs.credentials.play)
    implementation(libs.googleid)

    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.compose.material.icons.extended)
    debugImplementation(libs.compose.ui.tooling)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.ktor.client.mock)
}
