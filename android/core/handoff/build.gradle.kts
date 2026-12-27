plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

dependencies {
    api(project(":core:matter"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
