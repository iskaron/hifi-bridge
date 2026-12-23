import java.security.KeyStore
import java.security.MessageDigest

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

// The certificate every APK is signed with: a public fingerprint, tracked in Git.
val signingKey = file("../../.signing/debug.keystore")
val signingPin = file("../debug-signing-cert.sha256")

fun checkSigningKey() {
    val help = "Restore app/.signing/debug.keystore from your backup (app/README.md, \"Signing\")."
    if (!signingPin.isFile) throw GradleException("Missing ${signingPin.name}. $help")
    if (!signingKey.isFile) throw GradleException("Signing key missing. No new key is generated. $help")
    val store = KeyStore.getInstance(signingKey, "android".toCharArray())
    val certificate = store.getCertificate("androiddebugkey")
        ?: throw GradleException("Signing key has no androiddebugkey entry. $help")
    val actual = MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
        .joinToString("") { "%02x".format(it) }
    if (actual != signingPin.readText().trim()) {
        throw GradleException("Signing key does not match ${signingPin.name}. $help")
    }
}

tasks.matching { it.name.startsWith("validateSigning") }.configureEach {
    // Gradle would otherwise skip it after the key file was replaced.
    outputs.upToDateWhen { false }
    doFirst { checkSigningKey() }
}

android {
    namespace = "net.cativa.apps.hifi_bridge"
    // 37.0 is the first SDK with public BluetoothDevice.connect()/disconnect(); targetSdk stays Flutter's.
    compileSdk = 37
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "net.cativa.apps.hifi_bridge"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        manifestPlaceholders["appLabel"] = "Hi-Fi Bridge"
    }

    // The one signing key of this app (app/.signing, git-ignored). It is never
    // generated here; checkSigningKey below fails the build without it.
    signingConfigs.getByName("debug") {
        storeFile = signingKey
        storePassword = "android"
        keyAlias = "androiddebugkey"
        keyPassword = "android"
    }

    testOptions {
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            it.systemProperty("robolectric.graphicsMode", "NATIVE")
            // Android's TLS provider in the unit test JVM reflects into java.net.
            it.jvmArgs("--add-opens=java.base/java.net=ALL-UNNAMED")
        }
    }

    buildTypes {
        debug {
            // Installs beside a production build, with its own data and widgets.
            applicationIdSuffix = ".debug"
            manifestPlaceholders["appLabel"] = "Hi-Fi Bridge Dev"
        }
        release {
            // Not a release signature: there is no release key yet.
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}

dependencies {
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.15.1")
    testImplementation("androidx.test:core:1.6.1")
}

// The Flutter Gradle plugin does not declare this input of the unit test
// resource packaging; Gradle 9 refuses the build without it.
tasks.matching { it.name.startsWith("package") && it.name.endsWith("UnitTestForUnitTest") }.configureEach {
    dependsOn(tasks.matching { it.name.startsWith("copyFlutterAssets") })
}
