package io.aeris.qalipsis.legacy

import io.kotest.matchers.shouldBe
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.annotations.ScenarioParameter
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.netty.handler.codec.http.HttpMethod
import io.qalipsis.plugins.netty.configuration.defaults
import io.qalipsis.plugins.netty.http.spec.closeHttp
import io.qalipsis.plugins.netty.http.spec.http
import io.qalipsis.plugins.netty.netty
import java.time.Duration

/** Health probe written for QALIPSIS 0.17: stages were declared with absolute minion counts. */
class HealthProbeScenario {

    @Scenario(name = "health-probe", description = "Probes the health endpoint", version = "1.0")
    fun healthProbe(
        @ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(minionsCount = 100, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                    stage(minionsCount = 100, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                }
            }
            netty().defaults {
                httpConnection {
                    url(baseUrl)
                    keepConnectionAlive = true
                }
            }
        }
            .start()
            .returns { Unit }
            .configure { name = "start-probe" }
            .netty().http {
                name = "get-health"
                request { _, _ -> simple(HttpMethod.GET, "/health") }
            }
            .verify { result -> result.response?.statusCode shouldBe 200 }
            .configure { name = "verify-health" }
            .netty().closeHttp("get-health")
    }
}
