rootProject.name = "qalipsis-scenario-validation"

pluginManagement {
    // The plugins {} block of build.gradle.kts cannot read a property, so the version is resolved
    // here instead. `-Pqalipsis.gradle.plugin.version=…` overrides gradle.properties.
    val qalipsisGradlePluginVersion =
        (extra.properties["qalipsis.gradle.plugin.version"] as String?)
            ?: error("The property qalipsis.gradle.plugin.version is not set in gradle.properties")

    repositories {
        gradlePluginPortal()
        mavenCentral()
        mavenLocal()
    }

    plugins {
        id("io.qalipsis.bootstrap") version qalipsisGradlePluginVersion
    }
}

dependencyResolutionManagement {
    repositories {
        mavenCentral()
        mavenLocal()
        // A snapshot of QALIPSIS, such as QALIPSIS_VERSION=0.19.b-SNAPSHOT, is resolved from the snapshot repository.
        if ((providers.gradleProperty("qalipsis.version").orNull ?: "").endsWith("-SNAPSHOT")) {
            maven("https://maven.qalipsis.com/repository/oss-snapshots/")
        }
    }
}
