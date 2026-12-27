plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

dependencies {
    api(project(":core:language"))
    // 手机和电脑的 ONNX Runtime 接口相同、安装包不同，由使用方各自提供。
    compileOnly(libs.onnxruntime.jvm)
    testImplementation(libs.junit)
    testImplementation(libs.onnxruntime.jvm)
}
