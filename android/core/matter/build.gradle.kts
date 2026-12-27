plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
}

dependencies {
    api(project(":core:model"))
    api(project(":core:knowledge"))
    api(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}
