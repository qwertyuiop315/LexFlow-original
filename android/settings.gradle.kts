pluginManagement {
    repositories {
        google {
            content {
                includeGroupByRegex("com\\.android.*")
                includeGroupByRegex("com\\.google.*")
                includeGroupByRegex("androidx.*")
            }
        }
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode = RepositoriesMode.FAIL_ON_PROJECT_REPOS
    repositories {
        google()
        mavenCentral()
    }
}

rootProject.name = "lexflow"

// core 是纯 Kotlin，不依赖安卓，可以直接在电脑上测试和测评。
include(":core:model")
include(":core:knowledge")
include(":core:language")
include(":core:semantics")
include(":core:perception")
include(":core:inspect")
include(":core:matter")
include(":core:handoff")

// platform 封装系统能力（存储、密钥、提醒、网络），app 只放界面和系统入口。
include(":platform")
include(":app")

// 在电脑上跑的测评工具，和手机共用同一份 core 代码。
include(":tools:evaluate")
