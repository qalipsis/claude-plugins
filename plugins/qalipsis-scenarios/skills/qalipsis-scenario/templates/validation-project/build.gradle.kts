plugins {
    // Version comes from qalipsis.gradle.plugin.version, resolved in settings.gradle.kts.
    id("io.qalipsis.bootstrap")
}

description = "Verification harness for generated QALIPSIS scenarios"

group = "io.qalipsis.validation"
version = "1.0.0"

/**
 * Reads a pinned version from gradle.properties, failing loudly rather than silently verifying
 * against whatever the plugin happens to default to.
 */
fun pinnedVersion(property: String): String =
    providers.gradleProperty(property).orNull
        ?: error("The property $property is not set in gradle.properties")

qalipsis {
    // The QALIPSIS version the BOM resolves to. The plugin also reads qalipsis.version on its
    // own; setting it explicitly keeps the harness honest when that default changes.
    version(pinnedVersion("qalipsis.version"))

    // Every OSS plugin is on the classpath so that any generated scenario is verified here,
    // whichever technologies the user picked.
    plugins {
        all()
    }
}

dependencies {
    val kotestVersion = pinnedVersion("kotest.version")
    val jacksonVersion = pinnedVersion("jackson.version")

    // Kotlin scenarios assert with Kotest inside verify {} blocks, which is main-source code.
    // The YAML and JSON scenarios do not need them.
    implementation("io.kotest:kotest-assertions-core-jvm:$kotestVersion")
    implementation("io.kotest:kotest-assertions-json-jvm:$kotestVersion")
    implementation("com.fasterxml.jackson.module:jackson-module-kotlin:$jacksonVersion")

    // The JMS and Jakarta EE Messaging steps check that the client library of their provider is on the
    // classpath. The open-source clients are added so that activemq, artemis and amqp validate;
    // ibmmq and sqs need the user's own dependency. The javax (JMS) and Jakarta clients share their
    // class names, so scripts/validate.sh verifies the jms.* scenarios in a run of their own.
    if (findProperty("qalipsis.validation.messaging") == "jms") {
        runtimeOnly("org.apache.activemq:activemq-client:${pinnedVersion("activemq.version")}")
        runtimeOnly("org.apache.activemq:artemis-jms-client:${pinnedVersion("artemis.version")}")
        runtimeOnly("org.apache.qpid:qpid-jms-client:${pinnedVersion("qpid.jms.version")}")
    } else {
        runtimeOnly("org.apache.activemq:activemq-client-jakarta:${pinnedVersion("activemq.jakarta.version")}")
        runtimeOnly("org.apache.activemq:artemis-jakarta-client:${pinnedVersion("artemis.version")}")
        runtimeOnly("org.apache.qpid:qpid-jms-client:${pinnedVersion("qpid.jakarta.version")}")
    }
}

// The YAML and JSON scenarios are verified with the values of validation.properties, written by
// scripts/validate.sh: a scenario is only loaded when its properties without default and its
// secrets have a value.
val validationProperties = layout.projectDirectory.file("validation.properties").asFile
tasks.named<JavaExec>("qalipsisValidateScenarios") {
    inputs.files(fileTree("src/main/resources/scenarios"))
    if (validationProperties.isFile) {
        validationProperties.readLines().filter { it.isNotBlank() && !it.startsWith("#") }
            .forEach { args("-c", it) }
    }
}
