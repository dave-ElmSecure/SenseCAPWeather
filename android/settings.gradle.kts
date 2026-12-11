// Gradle settings for the SenseCAP Weather Android app: where plugins and
// libraries come from, and the one module (`:app`) this build contains.
pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}

dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
        // Espressif publishes esp-idf-provisioning-android only through JitPack. Scoped to that
        // one group so no other artifact can ever be resolved from (or substituted via) JitPack.
        maven("https://jitpack.io") {
            content { includeGroup("com.github.espressif") }
        }
    }
}

rootProject.name = "SenseCAP_Weather"
include(":app")
