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

import io.kotest.matchers.comparables.shouldBeLessThan
import io.kotest.matchers.nulls.shouldNotBeNull
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.annotations.ScenarioParameter
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.map
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.qalipsis.plugins.netty.configuration.defaults
import io.qalipsis.plugins.netty.netty
import io.qalipsis.plugins.netty.tcp.spec.closeTcp
import io.qalipsis.plugins.netty.tcp.spec.tcp
import io.qalipsis.plugins.netty.tcp.spec.tcpWith
import java.time.Duration

/**
 * TCP journey against an echo server, reusing one connection for the follow-up requests.
 *
 * Prerequisites: an echo server listening on `tcp.host`:`tcp.port`.
 *
 * The first step opens the connection and the second reuses it with `tcpWith`, which is the
 * difference between measuring the protocol and measuring the handshake. `closeTcp` releases it
 * after the last request that needs it.
 */
class TcpEchoScenario {

    @Scenario(name = "tcp-echo", description = "Sends TCP frames on a reused connection", version = "1.0")
    fun tcpEcho(
        @ScenarioParameter("tcp.host", defaultValue = "localhost") host: String,
        @ScenarioParameter("tcp.port", defaultValue = "2701") port: Int,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(
                        minionsPercentage = 100.0,
                        rampUpDuration = Duration.ofSeconds(15),
                        totalDuration = Duration.ofSeconds(60),
                    )
                }
            }
            netty().defaults {
                tcpConnection {
                    address(host, port)
                    noDelay = true
                    keepConnectionAlive = true
                }
            }
        }
            .start()
            .returns { context -> "Hello from minion ${context.minionId}" }
            .configure { name = "generate-frame" }

            .netty().tcp {
                name = "open-connection"
                request { _, input -> input.toByteArray() }
            }
            .verify { result ->
                result.meters.timeToSuccessfulConnect.shouldNotBeNull() shouldBeLessThan Duration.ofSeconds(1)
            }
            .configure { name = "verify-connection" }
            .map { result -> result.response!! }
            .configure { name = "keep-response" }

            .netty().tcpWith("open-connection") {
                name = "send-on-reused-connection"
                request { _, input -> input }
                iterate(10, Duration.ofMillis(100))
            }
            .verify { result ->
                result.meters.timeToLastByte.shouldNotBeNull() shouldBeLessThan Duration.ofMillis(500)
            }
            .configure { name = "verify-reused-request" }
            .netty().closeTcp("open-connection")
    }
}
