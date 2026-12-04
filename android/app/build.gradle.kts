import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

fun readVersionFromPython(): Pair<String, Int> {
    val versionFile = rootProject.file("../src/version.py")
    val content = versionFile.readText(Charsets.UTF_8)
    val match = Regex("""APP_VERSION\s*=\s*["'][vV]?(\d+)\.(\d+)\.(\d+)["']""").find(content)
        ?: error("Could not parse APP_VERSION from ${versionFile.absolutePath}")
    val major = match.groupValues[1].toInt()
    val minor = match.groupValues[2].toInt()
    val patch = match.groupValues[3].toInt()
    val vName = "$major.$minor.$patch"
    val vCode = major * 10000 + minor * 100 + patch
    return vName to vCode
}

val (appVersionName, appVersionCode) = readVersionFromPython()

val preparePythonSrc by tasks.registering(Sync::class) {
    from(rootProject.file("../src")) {
        include("**/*.py")
        exclude("**/__pycache__/**", "**/*.pyc")
    }
    into(layout.buildDirectory.dir("generated/python_src/src"))
}

val prepareWebAssets by tasks.registering {
    val repoRootDir = rootProject.file("..")
    val localAssetsDir = file("src/main/assets")
    val fontsDir = File(localAssetsDir, "fonts")
    val outAssetsDir = layout.buildDirectory.dir("generated/web_assets/assets")
    val legalFiles = listOf("LICENSE", "PRIVACY.md", "TERMS.md", "THIRD_PARTY_LICENSES.md")

    inputs.file(File(localAssetsDir, "mobile_app.html"))
    inputs.file(File(localAssetsDir, "mobile_app.css"))
    inputs.file(File(localAssetsDir, "mobile_app.js"))
    inputs.file(File(localAssetsDir, "android_bridge_shim.js"))
    legalFiles.forEach { name ->
        inputs.file(File(repoRootDir, name))
    }
    inputs.dir(fontsDir)
    outputs.dir(outAssetsDir)

    doLast {
        val outDir = outAssetsDir.get().asFile
        outDir.deleteRecursively()
        outDir.mkdirs()

        File(localAssetsDir, "mobile_app.html").copyTo(File(outDir, "index.html"), overwrite = true)
        listOf("mobile_app.css", "mobile_app.js", "android_bridge_shim.js").forEach { name ->
            File(localAssetsDir, name).copyTo(File(outDir, name), overwrite = true)
        }
        val legalOutDir = File(outDir, "legal").apply { mkdirs() }
        legalFiles.forEach { name ->
            File(repoRootDir, name).copyTo(File(legalOutDir, name), overwrite = true)
        }
        if (fontsDir.isDirectory) {
            fontsDir.copyRecursively(File(outDir, "fonts"), overwrite = true)
        }
    }
}

val keystoreProps = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.isFile) {
        f.inputStream().use { load(it) }
    }
}

android {
    namespace = "com.tradebot0.android"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.tradebot0.android"
        minSdk = 26
        targetSdk = 35
        versionCode = appVersionCode
        versionName = appVersionName

        ndk {
            abiFilters += listOf("arm64-v8a")
        }
    }

    buildFeatures {
        buildConfig = true
    }

    flavorDimensions += "distribution"
    productFlavors {
        create("github") {
            dimension = "distribution"
            buildConfigField("boolean", "ALLOW_SELF_UPDATE_INSTALL", "true")
        }
        create("play") {
            dimension = "distribution"
            buildConfigField("boolean", "ALLOW_SELF_UPDATE_INSTALL", "false")
        }
    }

    signingConfigs {
        create("release") {
            val sf = keystoreProps.getProperty("storeFile")
            if (!sf.isNullOrBlank()) {
                storeFile = rootProject.file(sf)
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            if (!keystoreProps.getProperty("storeFile").isNullOrBlank()) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    sourceSets {
        getByName("main") {
            assets.setSrcDirs(listOf(layout.buildDirectory.dir("generated/web_assets/assets")))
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

chaquopy {
    defaultConfig {
        version = "3.13"
        buildPython("C:/Users/will0/AppData/Local/Programs/Python/Python313/python.exe")
        pip {
            install("requests==2.34.2")
            install("websockets==17.4")
            install("aiohttp==3.14.5")
            install("certifi")
        }
    }
    sourceSets {
        getByName("main") {
            srcDir(layout.buildDirectory.dir("generated/python_src"))
        }
    }
}

tasks.configureEach {
    if (name != "preparePythonSrc" && name != "prepareWebAssets" &&
        (name == "preBuild" || name.contains("Python") || name.contains("Assets"))
    ) {
        dependsOn(preparePythonSrc, prepareWebAssets)
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.10.1")
    implementation("androidx.webkit:webkit:1.13.0")
    implementation("androidx.lifecycle:lifecycle-process:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.datastore:datastore-preferences:1.1.4")
    implementation("androidx.core:core-splashscreen:1.0.1")
    implementation("com.google.crypto.tink:tink-android:1.17.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.1")
}
