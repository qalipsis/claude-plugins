package io.aeris.qalipsis.legacy

import io.kotest.matchers.shouldBe
import io.qalipsis.api.annotations.Property
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.qalipsis.plugins.http.ConnectionStrategyType
import io.qalipsis.plugins.http.configuration.defaults
import io.qalipsis.plugins.http.http
import io.qalipsis.plugins.http.httpApache
import io.qalipsis.plugins.http.request.HttpMethod
import java.time.Duration

/** Health probe written for QALIPSIS 0.17: stages were declared with absolute minion counts. */
class HealthProbeScenario {

    @Scenario(name = "health-probe", description = "Probes the health endpoint", version = "1.0")
    fun healthProbe(
        @Property(name = "http.base-url", orElse = "http://localhost:8080") baseUrl: String,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(minionsCount = 100, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                    stage(minionsCount = 100, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                }
            }
            httpApache().defaults {
                connect {
                    url(baseUrl)
                    connectionStrategy {
                        strategyType = ConnectionStrategyType.WARMUP
                        shared = false
                    }
                }
            }
        }
            .start()
            .returns { Unit }
            .configure { name = "start-probe" }
            .httpApache().http {
                name = "get-health"
                request { _, _ -> simple(HttpMethod.GET, "/health") }
            }
            .verify { result -> result.response?.code shouldBe 200 }
            .configure { name = "verify-health" }
    }
}
