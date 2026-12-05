import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

val appVersion: String = rootProject.file("../VERSION").readText().trim()
val parts = appVersion.split(".").map { it.toIntOrNull() ?: 0 }
val appVersionCode = parts.getOrElse(0) { 0 } * 10000 +
    parts.getOrElse(1) { 0 } * 100 +
    parts.getOrElse(2) { 0 }

android {
    namespace = "me.jegxiao.lanlink"
    compileSdk {
        version = release(35)
    }

    defaultConfig {
        applicationId = "me.jegxiao.lanlink"
        minSdk = 29
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersion
        buildConfigField("boolean", "DEBUG_RELEASE_SIGNED", "false")
    }

    signingConfigs {
        create("release") {
            val envPath = System.getenv("RELEASE_KEYSTORE_PATH")
            val propsFile = rootProject.file("keystore.properties")
            if (!envPath.isNullOrBlank()) {
                storeFile = file(envPath)
                storePassword = System.getenv("RELEASE_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("RELEASE_KEY_ALIAS")
                keyPassword = System.getenv("RELEASE_KEY_PASSWORD")
            } else if (propsFile.exists()) {
                val props = Properties().apply {
                    propsFile.inputStream().use { load(it) }
                }
                storeFile = file(props.getProperty("storeFile"))
                storePassword = props.getProperty("storePassword")
                keyAlias = props.getProperty("keyAlias")
                keyPassword = props.getProperty("keyPassword")
            }
        }
    }

    val releaseSigning = signingConfigs.findByName("release")
        ?.takeIf { it.storeFile != null }

    buildTypes {
        debug {
            // Android Studio's Run button uses the debug variant. When the
            // local release keystore is available, sign debug with it so a
            // local debug build and a GitHub release APK can replace each
            // other without uninstalling.
            if (releaseSigning != null) {
                signingConfig = releaseSigning
            }
            buildConfigField(
                "boolean",
                "DEBUG_RELEASE_SIGNED",
                if (releaseSigning != null) "true" else "false",
            )
        }
        release {
            signingConfig = releaseSigning
            optimization {
                enable = false
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.documentfile)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons.core)

    implementation(libs.okhttp)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.zxing.android.embedded)

    debugImplementation(libs.androidx.compose.ui.tooling)
}