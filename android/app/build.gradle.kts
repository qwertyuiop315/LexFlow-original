import org.jetbrains.kotlin.gradle.tasks.KotlinCompile

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.roborazzi)
}

android {
    namespace = "com.lexflow.pocket"
    compileSdk = libs.versions.compileSdk.get().toInt()
    defaultConfig {
        applicationId = "com.lexflow.pocket"
        minSdk = libs.versions.minSdk.get().toInt()
        targetSdk = libs.versions.targetSdk.get().toInt()
        versionCode = 1
        versionName = "1.0.0"
        testInstrumentationRunner = "com.lexflow.pocket.PhoneRunner"
    }

    val keystore = providers.environmentVariable("POCKET_KEYSTORE").orNull
    if (keystore != null) {
        signingConfigs.create("release") {
            storeFile = file(keystore)
            storePassword = providers.environmentVariable("POCKET_KEYSTORE_PASSWORD").get()
            keyAlias = providers.environmentVariable("POCKET_KEY_ALIAS").get()
            keyPassword = providers.environmentVariable("POCKET_KEY_PASSWORD").get()
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // 没有配置正式签名时用调试签名，方便直接装到手机上试用。
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }
    // 手机装 arm64 的包，模拟器装 x86_64 的。推理引擎一种处理器二十多兆，合在一起手机上白占地方。
    splits.abi {
        isEnable = true
        reset()
        include("arm64-v8a", "x86_64")
    }
    buildFeatures.compose = true
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging.resources.excludes += listOf("META-INF/{AL2.0,LGPL2.1}", "META-INF/versions/9/OSGI-INF/MANIFEST.MF")
    lint {
        warningsAsErrors = true
        // 依赖版本统一在 libs.versions.toml 里管理，由人决定什么时候升级。
        disable += listOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
    }
    sourceSets {
        named("test") { kotlin.srcDir("src/sharedTest/kotlin") }
        named("androidTest") {
            // 手机的正则引擎和加密库与电脑不同，核心逻辑的测试在手机上再跑一遍。
            // 鉴别模块只取读标识、验签名的部分；解码器和模型在手机上对不对，由 platform 模块的那几条测。
            kotlin.srcDirs(listOf("language", "matter", "handoff").map { "../core/$it/src/test/kotlin" } + "../core/inspect/src/test/kotlin/com/lexflow/pocket/inspect/file" + "../platform/src/androidTest/kotlin" + "src/sharedTest/kotlin")
            resources.srcDirs("../../contracts", "../../backend/app/data/everyday", "../core/matter/src/test/resources")
            assets.srcDirs("src/test/resources/journey", "../platform/src/androidTest/assets")
        }
    }
    testOptions.unitTests {
        isIncludeAndroidResources = true
        all {
            it.systemProperty("robolectric.graphicsMode", "NATIVE")
            // 模型和画面占的是堆外内存，几个测试类攒在一个进程里会涨到 3 GB 以上，所以一类一个进程。
            it.setForkEvery(1)
        }
    }
}

// 单元测试在电脑上跑，用电脑版的推理引擎替换手机版。
configurations.matching { it.name.endsWith("UnitTestRuntimeClasspath") }.configureEach {
    exclude(group = "com.microsoft.onnxruntime", module = "onnxruntime-android")
}

dependencies {
    implementation(project(":platform"))
    implementation(platform(libs.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.camera.camera2)
    implementation(libs.androidx.camera.view)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.glance.appwidget)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.androidx.work.runtime)
    implementation(libs.compose.foundation)
    implementation(libs.compose.material3)
    implementation(libs.compose.ui)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.zxing.core)
    androidTestImplementation(libs.androidx.test.ext.junit)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.uiautomator)
    // 核心测试里找法条、归类材料要用句向量模型。
    androidTestRuntimeOnly(libs.sentence.model) { isTransitive = false }
    testImplementation(libs.androidx.test.ext.junit)
    testImplementation(libs.androidx.work.testing)
    testImplementation(libs.compose.ui.test.junit4)
    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.onnxruntime.jvm)
    testImplementation(libs.robolectric)
    testImplementation(libs.roborazzi)
    testImplementation(libs.roborazzi.compose)
    debugImplementation(libs.compose.ui.test.manifest)
}

// 上面借来的测试要用鉴别模块里不公开的类，和它自己的测试一样。
tasks.withType<KotlinCompile>().matching { it.name.endsWith("AndroidTestKotlin") }.configureEach {
    friendPaths.from(libraries.filter { "core/inspect/" in it.invariantSeparatorsPath })
}
