plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "ir.neel.iranaccess"
    compileSdk = 35

    defaultConfig {
        applicationId = "ir.neel.iranaccess"
        minSdk = 23
        targetSdk = 35
        versionCode = 1
        versionName = "1.1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.webkit:webkit:1.12.1")

    // Native sing-box Android core. Version is pinned for reproducible builds.
    // The AAR is supplied by the matching upstream GitHub Release via JitPack.
    implementation("com.github.singbox-android:libbox:1.14.0")
}
