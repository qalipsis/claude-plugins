package io.aeris.qalipsis.shop

import io.kotest.matchers.shouldBe
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.annotations.ScenarioParameter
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

/** Posts orders to the shop API. */
class OrderScenario {

    @Scenario(name = "post-orders", description = "Posts orders", version = "1.0")
    fun postOrders(
        @ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(minionsPercentage = 100.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                    stage(minionsPercentage = 100.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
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
            .configure { name = "start-orders" }
            .httpApache().http {
                name = "post-order"
                request { _, _ -> simple(HttpMethod.POST, "/api/orders") }
            }
            .verify { result -> result.response?.code shouldBe 201 }
            .configure { name = "verify-order" }
    }
}
