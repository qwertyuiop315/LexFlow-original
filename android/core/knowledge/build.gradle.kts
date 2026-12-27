plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// 测试直接用随应用发布的那一份知识包。
sourceSets.test { resources.srcDir(rootDir.resolve("../backend/app/data/everyday")) }

dependencies {
    api(project(":core:model"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
