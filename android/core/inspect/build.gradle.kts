plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// 测试直接用随应用发布的那几份权重；写作风格的权重和电脑端是同一个文件。
sourceSets.test { resources.srcDirs(rootDir.resolve("platform/models"), rootDir.resolve("../services/ai-origin/models")) }

dependencies {
    api(project(":core:perception"))
    api(libs.kotlinx.serialization.json)
    // 手机和电脑的 ONNX Runtime 接口相同、安装包不同，由使用方各自提供。
    compileOnly(libs.onnxruntime.jvm)
    testImplementation(libs.junit)
    testImplementation(libs.onnxruntime.jvm)
}
