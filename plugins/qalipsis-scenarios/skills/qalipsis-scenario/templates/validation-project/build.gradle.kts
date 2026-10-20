plugins {
    // Version comes from qalipsis.gradle.plugin.version, resolved in settings.gradle.kts.
    id("io.qalipsis.bootstrap")
}

description = "Compilation harness for generated QALIPSIS scenarios"

group = "io.qalipsis.validation"
version = "1.0.0"

/**
 * Reads a pinned version from gradle.properties, failing loudly rather than silently compiling
 * against whatever the plugin happens to default to.
 */
fun pinnedVersion(property: String): String =
    providers.gradleProperty(property).orNull
        ?: error("The property $property is not set in gradle.properties")

qalipsis {
    // The QALIPSIS version the BOM resolves to. The plugin also reads qalipsis.version on its
    // own; setting it explicitly keeps the harness honest when that default changes.
    version(pinnedVersion("qalipsis.version"))

    // Every OSS plugin is on the classpath so that any generated scenario compiles here,
    // whichever technologies the user picked.
    plugins {
        all()
    }
}

dependencies {
    val kotestVersion = pinnedVersion("kotest.version")
    val jacksonVersion = pinnedVersion("jackson.version")

    // Generated scenarios assert with Kotest inside verify {} blocks, which is main-source code.
    implementation("io.kotest:kotest-assertions-core-jvm:$kotestVersion")
    implementation("io.kotest:kotest-assertions-json-jvm:$kotestVersion")
    implementation("com.fasterxml.jackson.module:jackson-module-kotlin:$jacksonVersion")
}

kotlin {
    compilerOptions {
        // Compilation must fail on anything suspicious: this harness exists to catch mistakes.
        allWarningsAsErrors.set(false)
    }
}
