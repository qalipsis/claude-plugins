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
import io.kotest.matchers.equality.shouldBeEqualToComparingFields
import io.kotest.matchers.nulls.shouldNotBeNull
import io.kotest.matchers.shouldBe
import io.qalipsis.api.annotations.Property
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.meters.steps.timer
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.filterNotNull
import io.qalipsis.api.steps.innerJoin
import io.qalipsis.api.steps.map
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.qalipsis.plugins.http.ConnectionStrategyType
import io.qalipsis.plugins.http.configuration.defaults
import io.qalipsis.plugins.http.http
import io.qalipsis.plugins.http.httpApache
import io.qalipsis.plugins.http.request.HttpMethod
import io.qalipsis.plugins.kafka.configuration.defaults
import io.qalipsis.plugins.kafka.consumer.consume
import io.qalipsis.plugins.kafka.kafka
import io.qalipsis.plugins.kafka.serdes.jsonSerde
import java.time.Duration
import org.apache.hc.core5.http.ContentType
import org.apache.kafka.clients.consumer.OffsetResetStrategy
import org.apache.kafka.common.serialization.Serdes

/**
 * Asynchronous journey: each minion pushes a device state over HTTP and the scenario verifies
 * that the service forwarded it to Kafka, unchanged and fast enough.
 *
 * Prerequisites:
 *  - the ingestion service at `http.base-url` accepting POST /data
 *  - Kafka at `kafka.bootstrap` with the topic `device-state`
 *
 * The Kafka consumer is a singleton step inside `innerJoin.on { }`: one minion drives it and the
 * records are correlated back to the minion that produced them, by device id and timestamp.
 * The join's 10 s timeout is how long a record waits for its counterpart before the iteration
 * is reported as failed.
 */
class KafkaJoinScenario(
    private val objectMapper: ObjectMapper,
) {

    @Scenario(
        name = "device-state-propagation",
        description = "Verifies that an HTTP push reaches Kafka unchanged",
        version = "1.0",
    )
    fun deviceStatePropagation(
        @Property(name = "http.base-url", orElse = "http://localhost:8080") baseUrl: String,
        @Property(name = "kafka.bootstrap", orElse = "localhost:9092") kafkaBootstrap: String,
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
            kafka().defaults {
                bootstrap(kafkaBootstrap)
            }
        }
            .start()
            .returns { context ->
                DeviceState(
                    deviceId = context.minionId,
                    timestamp = System.currentTimeMillis(),
                    batteryLevelPercentage = (Math.random() * 100).toInt(),
                )
            }
            .configure { name = "generate-device-state" }

            .httpApache().http {
                name = "push-device-state"
                request { context, deviceState ->
                    simple(HttpMethod.POST, "/data")
                        .body(objectMapper.writeValueAsString(deviceState), ContentType.APPLICATION_JSON)
                        .addHeader("X-Device-Id", context.minionId)
                }
            }
            .verify { result -> result.response?.code shouldBe 202 }
            .configure { name = "verify-push-accepted" }
            .map { result -> result.input }
            .configure { name = "keep-device-state" }

            .innerJoin()
            .using { record -> "${record.value.deviceId}:${record.value.timestamp}" }
            .on { scenario ->
                scenario.kafka()
                    .consume {
                        name = "consume-device-state"
                        topics("device-state")
                        groupId("qalipsis-device-state")
                        pollTimeout(Duration.ofMillis(250))
                        offsetReset(OffsetResetStrategy.EARLIEST)
                    }
                    .flatten(Serdes.ByteArray().deserializer(), jsonSerde<DeviceState>().deserializer())
            }
            .having { record ->
                val value = record.value.record.value!!
                "${value.deviceId}:${value.timestamp}"
            }
            .configure {
                name = "join-push-with-kafka"
                timeout(Duration.ofSeconds(10))
            }
            .filterNotNull()
            .timer("time-to-kafka") { _, (deviceState, kafkaResult) ->
                Duration.ofMillis(kafkaResult.record.receivedTimestamp - deviceState.timestamp)
            }
            .shouldSatisfy { percentile(95.0).isLessThan(Duration.ofSeconds(2)) }
            .verify { (deviceState, kafkaResult) ->
                kafkaResult.record.value.shouldNotBeNull() shouldBeEqualToComparingFields deviceState
            }
            .configure { name = "verify-kafka-record" }
    }

    /**
     * Payload pushed over HTTP and expected back from Kafka.
     */
    data class DeviceState(
        val deviceId: String,
        val timestamp: Long,
        val batteryLevelPercentage: Int,
    )
}
