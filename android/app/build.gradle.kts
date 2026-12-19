import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

// One version for every platform: read it from the desktop app's version.py.
val repoRoot = rootProject.projectDir.parentFile
val emberVersion: String = Regex("\"([0-9.]+)\"")
    .find(repoRoot.resolve("version.py").readText())!!.groupValues[1]
val emberVersionCode: Int = emberVersion.split(".").map { it.toInt() }
    .let { (it.getOrElse(0) { 0 } * 10000) + (it.getOrElse(1) { 0 } * 100) + it.getOrElse(2) { 0 } }

// The desktop Python code (search, Daily Mix, New Finds) runs unchanged inside the
// app. Copy the shared modules and the bundled fonts in, so there's one copy of each.
val sharedPy = layout.buildDirectory.dir("shared/python").get().asFile
val sharedRes = layout.buildDirectory.dir("shared/res").get().asFile
copy {
    from(repoRoot) { include("ytm.py", "taste.py", "storage.py", "lyrics.py", "spotify.py", "lastfm.py") }
    into(sharedPy)
}
copy {
    from(repoRoot.resolve("assets/fonts"))
    include("*.ttf")
    rename { it.replace("-", "_").replace(Regex("([a-z])([A-Z])"), "$1_$2").lowercase() }
    into(sharedRes.resolve("font"))
}

// Release signing: GitHub secrets when they're set, otherwise a local, uncommitted keystore/.
val signing = Properties().apply {
    val f = rootProject.file("keystore/signing.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
fun secret(env: String, key: String): String? =
    System.getenv(env)?.takeIf { it.isNotBlank() } ?: signing.getProperty(key)

android {
    namespace = "dev.senvor.ember"
    compileSdk = 35

    defaultConfig {
        applicationId = "dev.senvor.ember"
        minSdk = 26
        targetSdk = 35
        versionCode = emberVersionCode
        versionName = emberVersion
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64") }
    }

    signingConfigs {
        create("release") {
            val path = secret("EMBER_KEYSTORE", "storeFile")
            if (path != null) {
                storeFile = rootProject.file(path)
                storePassword = secret("EMBER_KEYSTORE_PASSWORD", "storePassword")
                keyAlias = secret("EMBER_KEY_ALIAS", "keyAlias")
                keyPassword = secret("EMBER_KEY_PASSWORD", "keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Signed only when the key is provided (GitHub secrets or a local keystore/ folder
            // that is never committed). Otherwise the release APK comes out unsigned.
            if (secret("EMBER_KEYSTORE", "storeFile") != null)
                signingConfig = signingConfigs.getByName("release")
        }
        debug {
            applicationIdSuffix = ".debug"
        }
    }

    sourceSets["main"].res.srcDir(sharedRes)

    compileOptions {
        isCoreLibraryDesugaringEnabled = true
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    packaging {
        resources.excludes += listOf("META-INF/{AL2.0,LGPL2.1}", "META-INF/DEPENDENCIES")
    }
}

chaquopy {
    defaultConfig {
        version = "3.11" // 3.12+ has no 32-bit ARM build; 3.11 keeps older phones in
        pip {
            // Pinned to the same versions as requirements.txt; bump them together.
            install("ytmusicapi==1.12.4")
            // Only used for YouTube playlist search (popular playlists first).
            // Audio streams still come from NewPipeExtractor, see Streams.kt.
            install("yt-dlp==2026.12.12")
        }
    }
    sourceSets {
        getByName("main") {
            srcDir("src/main/python")
            srcDir(sharedPy)
        }
    }
}

dependencies {
    val media3 = "1.5.1"
    implementation("androidx.media3:media3-exoplayer:$media3")
    implementation("androidx.media3:media3-session:$media3")
    implementation("androidx.media3:media3-datasource-okhttp:$media3")

    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.palette:palette-ktx:1.0.0")
    implementation("io.coil-kt:coil-compose:2.7.0")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-guava:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.github.teamnewpipe:NewPipeExtractor:v0.27.1")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs_nio:2.1.4")

    androidTestImplementation(composeBom)
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test:rules:1.6.1")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
