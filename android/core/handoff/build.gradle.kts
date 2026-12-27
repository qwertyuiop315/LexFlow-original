plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// 和网页端、后端共用的对照数据。
sourceSets.test { resources.srcDir(rootDir.resolve("../contracts")) }

dependencies {
    api(project(":core:matter"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
