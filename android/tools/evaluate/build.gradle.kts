plugins {
    alias(libs.plugins.kotlin.jvm)
    alias(libs.plugins.kotlin.serialization)
    application
}

dependencies {
    implementation(project(":core:inspect"))
    implementation(project(":core:perception"))
    implementation(project(":core:semantics"))
    implementation(project(":core:matter"))
    runtimeOnly(libs.sentence.model) { isTransitive = false }
    implementation(libs.onnxruntime.jvm)
    implementation(libs.kotlinx.serialization.json)
    testImplementation(libs.junit)
}

application {
    mainClass = "com.lexflow.pocket.evaluate.MainKt"
    applicationDefaultJvmArgs = listOf("-Dstdout.encoding=UTF-8", "-Dfile.encoding=UTF-8")
}
