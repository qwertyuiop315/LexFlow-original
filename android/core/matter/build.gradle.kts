plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// 测试直接用随应用发布的那一份知识包。
sourceSets.test { resources.srcDir(rootDir.resolve("../backend/app/data/everyday")) }

dependencies {
    api(project(":core:knowledge"))
    api(project(":core:language"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
    // 找法条、归类材料用真实的句向量模型来测。
    testImplementation(project(":core:semantics"))
    testImplementation(libs.onnxruntime.jvm)
    testRuntimeOnly(libs.sentence.model) { isTransitive = false }
}
