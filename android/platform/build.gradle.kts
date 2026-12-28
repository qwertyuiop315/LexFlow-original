import groovy.json.JsonSlurper
import java.security.MessageDigest

plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.androidx.room)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.serialization)
    alias(libs.plugins.ksp)
}

android {
    namespace = "com.lexflow.pocket.platform"
    compileSdk = libs.versions.compileSdk.get().toInt()
    defaultConfig {
        minSdk = libs.versions.minSdk.get().toInt()
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    testOptions.unitTests.isIncludeAndroidResources = true
}

// 用官方插件而不是直接给 KSP 传目录：调试版和正式版同时编译时，两边会抢着写同一个文件。
room { schemaDirectory("$projectDir/schemas") }

/** 收齐随安装包发布的模型和知识包。模型逐个核对指纹，对不上就停止打包。 */
@CacheableTask
abstract class CollectAssets : DefaultTask() {
    @get:InputFile
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val manifest: RegularFileProperty

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.NAME_ONLY)
    abstract val models: ConfigurableFileCollection

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.NAME_ONLY)
    abstract val licenses: ConfigurableFileCollection

    @get:Classpath
    abstract val sentencePackage: ConfigurableFileCollection

    @get:InputFiles
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val knowledge: ConfigurableFileCollection

    @get:OutputDirectory
    abstract val output: DirectoryProperty

    @get:Inject
    abstract val archives: ArchiveOperations

    @get:Inject
    abstract val files: FileSystemOperations

    @TaskAction
    fun collect() {
        files.sync {
            into(output)
            into("models") {
                from(manifest, models)
                from(sentencePackage.map(archives::zipTree)) { include("*.onnx", "*.json") }
            }
            into("licenses") { from(licenses) }
            into("knowledge") { from(knowledge) }
        }
        val folder = output.dir("models").get().asFile
        val entries = (JsonSlurper().parse(manifest.get().asFile) as Map<*, *>)["models"] as List<*>
        entries.filterIsInstance<Map<*, *>>().forEach { entry ->
            val file = folder.resolve(entry["file"] as String)
            if (!file.isFile) throw GradleException("缺少模型 ${file.name}，请先运行 python backend/scripts/install_ocr_models.py")
            val actual = MessageDigest.getInstance("SHA-256").digest(file.readBytes()).joinToString("") { "%02x".format(it) }
            if (actual != entry["sha256"]) throw GradleException("${file.name} 和清单里的指纹不一致，不能打包")
        }
    }
}

val sentencePackage: Configuration by configurations.creating { isTransitive = false }

val collectAssets by tasks.registering(CollectAssets::class) {
    val backend = rootDir.resolve("../backend")
    manifest = file("models/manifest.json")
    models.from(fileTree("models") { include("*.onnx") })
    models.from(listOf("det", "rec").map { backend.resolve("models/ocr/ch_PP-OCRv4_${it}_infer.onnx") })
    models.from(rootDir.resolve("../services/ai-origin/models/cn.json"))
    licenses.from(fileTree("models/licenses"))
    sentencePackage.from(configurations.named("sentencePackage"))
    knowledge.from(fileTree(backend.resolve("app/data/everyday")) { include("laws.json", "cases.json", "channels.json", "playbooks/*.json") })
}

androidComponents {
    onVariants { variant -> variant.sources.assets?.addGeneratedSourceDirectory(collectAssets, CollectAssets::output) }
}

dependencies {
    api(project(":core:inspect"))
    api(project(":core:semantics"))
    api(project(":core:matter"))
    api(project(":core:handoff"))
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.exifinterface)
    implementation(libs.androidx.room.ktx)
    // 数据库对象由 app 组装，父类要看得见。
    api(libs.androidx.room.runtime)
    implementation(libs.kotlinx.coroutines.android)
    implementation(libs.okhttp)
    implementation(libs.onnxruntime.android)
    ksp(libs.androidx.room.compiler)
    "sentencePackage"(libs.sentence.model)
    androidTestImplementation(libs.androidx.test.runner)
    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.okhttp.mockwebserver)
    testImplementation(libs.robolectric)
}
