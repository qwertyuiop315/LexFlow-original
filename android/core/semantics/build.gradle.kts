plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

dependencies {
    api(project(":core:language"))
    compileOnly(libs.onnxruntime.jvm)
    testImplementation(libs.junit)
    testImplementation(libs.onnxruntime.jvm)
    // 只用包里的模型文件，不用它的代码。测试跑的就是随应用发布的那份权重。
    testRuntimeOnly(libs.sentence.model) { isTransitive = false }
}
