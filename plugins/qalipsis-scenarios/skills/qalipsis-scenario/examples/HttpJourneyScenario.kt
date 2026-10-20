/*
 * Copyright 2026 AERIS IT Solutions GmbH
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 */

package io.aeris.qalipsis.examples

import com.fasterxml.jackson.databind.ObjectMapper
import io.kotest.assertions.assertSoftly
import io.kotest.matchers.comparables.shouldBeLessThan
import io.kotest.matchers.nulls.shouldNotBeNull
import io.kotest.matchers.shouldBe
import io.kotest.matchers.string.shouldContain
import io.qalipsis.api.annotations.Property
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.meters.steps.timer
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.map
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.qalipsis.plugins.http.ConnectionStrategyType
import io.qalipsis.plugins.http.configuration.defaults
import io.qalipsis.plugins.http.http
import io.qalipsis.plugins.http.httpApache
import io.qalipsis.plugins.http.request.HttpMethod
import java.time.Duration
import org.apache.hc.core5.http.ContentType

/**
 * Checkout journey derived from an OpenAPI specification with an OAuth2 client-credentials flow.
 *
 * Prerequisites:
 *  - the orders API reachable at `http.base-url`
 *  - an OAuth2 client allowed on the `orders.write` scope, passed through `OAUTH_CLIENT_SECRET`
 *
 * Load: 200 minions in two stages of 50 %, 15 s ramp-up and 60 s per stage.
 * Reports: live console + HTML. Events and meters are recorded by default and exported only if
 * `qalipsis.yml` enables a target.
 *
 * Known limitation: every minion fetches its own token, so the authorization server takes the
 * same load as the API. Move the token step to a non-injected branch to share one token.
 */
class HttpJourneyScenario(
    private val objectMapper: ObjectMapper,
) {

    @Scenario(
        name = "checkout-journey",
        description = "Fetches an OAuth2 token, lists the cart and creates an order",
        version = "1.0",
    )
    fun checkoutJourney(
        @Property(name = "http.base-url", orElse = "http://localhost:8080") baseUrl: String,
        @Property(name = "oauth.token-url", orElse = "http://localhost:8081") tokenUrl: String,
        @Property(name = "oauth.client-id", orElse = "load-test") clientId: String,
        @Property(name = "oauth.client-secret") clientSecret: String,
        @Property(name = "orders.sku", orElse = "A-1") sku: String,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(
                        minionsPercentage = 50.0,
                        rampUpDuration = Duration.ofSeconds(15),
                        totalDuration = Duration.ofSeconds(60),
                    )
                    stage(
                        minionsPercentage = 50.0,
                        rampUpDuration = Duration.ofSeconds(15),
                        totalDuration = Duration.ofSeconds(60),
                    )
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
            .configure { name = "start-journey" }

            // The authorization server is a different host, so this step overrides the default url.
            .httpApache().http {
                name = "fetch-token"
                connect { url(tokenUrl) }
                request { _, _ ->
                    form(HttpMethod.POST, "/oauth/token")
                        .addFormField("grant_type", "client_credentials")
                        .addFormField("client_id", clientId)
                        .addFormField("client_secret", clientSecret)
                        .addFormField("scope", "orders.write")
                }
            }
            .verify { result -> result.response?.code shouldBe 200 }
            .configure { name = "verify-token" }
            .map { result -> objectMapper.readTree(result.response?.body).get("access_token").asText() }
            .configure { name = "extract-access-token" }

            .httpApache().http {
                name = "list-cart"
                request { _, token ->
                    simple(HttpMethod.GET, "/api/cart")
                        .addHeader("Authorization", "Bearer $token")
                        .addParameter("page", "1")
                }
            }
            .timer("time-to-last-byte-cart") { _, result -> result.meters.timeToLastByte!! }
            .shouldSatisfy { percentile(95.0).isLessThan(Duration.ofMillis(300)) }
            .verify { result ->
                assertSoftly {
                    result.response?.code shouldBe 200
                    result.response?.body.shouldNotBeNull() shouldContain "\"items\""
                    result.meters.timeToLastByte.shouldNotBeNull() shouldBeLessThan Duration.ofSeconds(1)
                }
            }
            .configure { name = "verify-cart" }
            // The HTTP step's result carries its own input, so the token flows on without re-parsing.
            .map { result -> result.input }
            .configure { name = "keep-token" }

            .httpApache().http {
                name = "create-order"
                request { context, token ->
                    simple(HttpMethod.POST, "/api/orders")
                        .addHeader("Authorization", "Bearer $token")
                        .addHeader("X-Minion-Id", context.minionId)
                        .body("""{"sku":"$sku","quantity":2}""", ContentType.APPLICATION_JSON)
                }
            }
            .verify { result ->
                assertSoftly {
                    result.response?.code shouldBe 201
                    result.response?.body.shouldNotBeNull() shouldContain "\"orderId\""
                }
            }
            .configure { name = "verify-order-created" }
    }
}
