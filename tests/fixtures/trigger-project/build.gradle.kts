plugins {
    kotlin("jvm") version "1.9.24"
    id("io.qalipsis.bootstrap") version "0.1.6"
}

qalipsis {
    version = "0.18.f"
}

dependencies {
    implementation("io.qalipsis.plugin:qalipsis-plugin-apache-http")
}
