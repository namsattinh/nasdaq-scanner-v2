import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// Version comes from the release tag (android-vX.Y.Z) via -PappVersionName; versionCode = X*10000+Y*100+Z.
val appVersionName: String = (findProperty("appVersionName") as String?) ?: "0.1.0-dev"
val appVersionCode: Int = appVersionName.substringBefore('-').split('.').let { p ->
    if (p.size == 3 && p.all { it.toIntOrNull() != null }) p[0].toInt() * 10000 + p[1].toInt() * 100 + p[2].toInt() else 1
}

// Robolectric 4.14.1 uses android-all-instrumented <sdk>-<build>-i7 (DefaultSdkProvider.PREINSTRUMENTED_VERSION = 7).
// One configuration per jar: both are versions of the same module, and Gradle conflict resolution would keep only one.
val robolectricRuntime: Configuration by configurations.creating { isTransitive = false }
val robolectricRuntime35: Configuration by configurations.creating { isTransitive = false }
val robolectricDepsDir = layout.buildDirectory.dir("robolectric-deps")
val robolectricDeps = tasks.register<Copy>("robolectricDeps") {
    from(robolectricRuntime)
    from(robolectricRuntime35)
    into(robolectricDepsDir)
}

android {
    namespace = "nz.nst.nasdaqscanner"
    compileSdk = 35
    defaultConfig {
        applicationId = "nz.nst.nasdaqscanner"
        minSdk = 26
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersionName
        buildConfigField("String", "BACKEND_URL", "\"https://nst-nasdaq-scanner.duckdns.org\"")
        // Real build facts for About (never hardcoded): commit and UTC build date come from CI.
        buildConfigField("String", "GIT_SHA", "\"${(System.getenv("GITHUB_SHA") ?: "local").take(7)}\"")
        buildConfigField("String", "BUILD_DATE", "\"${System.getenv("BUILD_DATE") ?: "dev"}\"")
        buildConfigField("String", "BUILD_NUMBER", "\"${System.getenv("GITHUB_RUN_NUMBER") ?: "0"}\"")
    }
    // Release signing only from CI secrets (never in git). Without them the release APK is unsigned
    // and the release workflow refuses to publish it.
    val ks = System.getenv("ANDROID_KEYSTORE_PATH")
    signingConfigs {
        if (!ks.isNullOrBlank()) {
            create("release") {
                storeFile = file(ks)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false
            isDebuggable = false
            if (!ks.isNullOrBlank()) signingConfig = signingConfigs.getByName("release")
        }
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
        }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint {
        abortOnError = true
        checkReleaseBuilds = true
        warningsAsErrors = false
        disable += setOf("GradleDependency", "NewerVersionAvailable", "OldTargetApi", "AndroidGradlePluginVersion")
    }
    testOptions {
        // Robolectric UI rendering tests (layout matrix: widths x font scales), JVM only, no emulator.
        unitTests.isIncludeAndroidResources = true
        unitTests.all {
            it.systemProperty("roborazzi.test.record", "true")
            it.maxHeapSize = "2g"
            // The Android framework jar is resolved by Gradle (cached, retried) instead of Robolectric's own
            // runtime downloader, which failed with IOExceptions on CI. Robolectric then runs offline.
            it.dependsOn(robolectricDeps)
            it.systemProperty("robolectric.offline", "true")
            it.systemProperty("robolectric.dependency.dir", robolectricDepsDir.get().asFile.absolutePath)
            it.testLogging {
                exceptionFormat = org.gradle.api.tasks.testing.logging.TestExceptionFormat.FULL
                showStandardStreams = true          // Robolectric names any missing jar on stderr
            }
        }
    }
    packaging {
        resources.excludes += setOf("/META-INF/{AL2.0,LGPL2.1}", "META-INF/versions/9/previous-compilation-data.bin")
    }
}

kotlin { compilerOptions { jvmTarget.set(JvmTarget.JVM_17) } }

dependencies {
    implementation(project(":core"))
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-process:2.8.7")
    testImplementation("junit:junit:4.13.2")
    // UI rendering tests only (never shipped in the APK).
    testImplementation("org.robolectric:robolectric:4.14.1")
    robolectricRuntime("org.robolectric:android-all-instrumented:14-robolectric-10818077-i7")   // SDK 34 (@Config)
    robolectricRuntime35("org.robolectric:android-all-instrumented:15-robolectric-12650502-i7")   // SDK 35 (default)
    testImplementation("io.github.takahirom.roborazzi:roborazzi:1.32.2")
    testImplementation("io.github.takahirom.roborazzi:roborazzi-compose:1.32.2")
    testImplementation("androidx.test:core:1.6.1")
    testImplementation(composeBom)
    testImplementation("androidx.compose.ui:ui-test-junit4")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
