// Build file for the SenseCAP Weather Android app. The build output is an
// APK: `./gradlew assembleDebug` or `./gradlew assembleRelease`
// (app/build/outputs/apk/<type>/). A release build is signed with the key
// described in `android/keystore.properties` (gitignored; keys storeFile —
// relative to android/ — storePassword, keyAlias, keyPassword). Without that
// file a release build falls back to the local debug key, with a warning, so
// a fresh clone still builds; scripts/release/build_release.sh refuses to.
import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

/** Release-signing settings read from `keystore.properties`, or null when that file is absent. */
val releaseKeystore: Properties? = rootProject.file("keystore.properties")
    .takeIf { it.exists() }
    ?.let { file -> Properties().apply { file.inputStream().use { load(it) } } }

android {
    namespace = "org.davemercer.sensecapweather"
    compileSdk {
        version = release(37) { minorApiLevel = 1 }
    }

    defaultConfig {
        applicationId = "org.davemercer.sensecapweather"
        minSdk = 29
        targetSdk = 37
        versionCode = 1
        // Must match MARKETING_VERSION in macos/project.yml —
        // scripts/release/build_release.sh checks it.
        versionName = "1.0.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (releaseKeystore != null) {
            create("release") {
                storeFile = rootProject.file(releaseKeystore.getProperty("storeFile"))
                storePassword = releaseKeystore.getProperty("storePassword")
                keyAlias = releaseKeystore.getProperty("keyAlias")
                keyPassword = releaseKeystore.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // R8 shrinks the APK (material-icons-extended alone is tens of MB unshrunk);
            // proguard-rules.pro keeps what reflection needs.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug").also {
                logger.warn("WARNING: android/keystore.properties not found — the release APK will be signed with the DEBUG key.")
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

    testOptions {
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(platform(libs.compose.bom))
    implementation(libs.compose.ui)
    implementation(libs.compose.ui.tooling.preview)
    implementation(libs.compose.material3)
    implementation(libs.compose.material.icons)
    debugImplementation(libs.compose.ui.tooling)
    implementation(libs.okhttp)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.osmdroid)
    implementation(libs.androidx.glance.appwidget)
    implementation(libs.androidx.glance.material3)
    implementation(libs.androidx.work.runtime)
    implementation(libs.esp.provisioning) {
        // The SDK's QR-code pairing path (never used here: the app pairs by BLE scan, like iOS)
        // drags in ML Kit, Google Play services, Firebase's data-transport telemetry, CameraX and
        // ZXing. Excluding them keeps Google telemetry and closed-source code out of the APK; the
        // SDK only touches those classes inside its scanQRCode() methods, which are never called.
        exclude(group = "com.google.mlkit")
        exclude(group = "com.google.android.gms")
        exclude(group = "com.google.android.odml")
        exclude(group = "com.google.android.datatransport")
        exclude(group = "com.google.firebase")
        exclude(group = "com.github.yuriy-budiyev")
        exclude(group = "com.google.zxing")
        exclude(group = "androidx.camera")
    }
    implementation(libs.eventbus) // the provisioning library reports BLE connection events on EventBus

    testImplementation(libs.junit)
    testImplementation(libs.org.json) // the real org.json; Android's copy is stubbed out in JVM tests
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.kotlinx.coroutines.test)
    androidTestImplementation(libs.androidx.test.junit)
    androidTestImplementation(libs.androidx.test.runner)
}
