plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

// 和网页端、后端共用的对照数据，以及事项引擎的样例剧本。
sourceSets.test { resources.srcDirs(rootDir.resolve("../contracts"), project(":core:matter").file("src/test/resources")) }

dependencies {
    api(project(":core:matter"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
