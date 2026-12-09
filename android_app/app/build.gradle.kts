plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.methyl.assistant"
    compileSdk = 35

    base {
        archivesName.set("Methyl")
    }

    defaultConfig {
        applicationId = "com.methyl.assistant"
        minSdk = 26
        targetSdk = 35
        versionCode = 2
        versionName = "2.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        viewBinding = true
    }

    androidResources {
        noCompress += listOf("task", "tflite", "bin")
    }
}

tasks.matching { it.name == "assembleDebug" }.configureEach {
    doLast {
        val outDir = layout.buildDirectory.dir("outputs/apk/debug").get().asFile
        val src = File(outDir, "Methyl-debug.apk")
        val dst = File(outDir, "Methyl.apk")
        if (src.exists()) {
            src.copyTo(dst, overwrite = true)
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.google.mediapipe:tasks-genai:0.10.24")
}
