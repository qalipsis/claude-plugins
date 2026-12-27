# QALIPSIS core DSL in Kotlin (0.19.a)

Kotlin is the fallback format of the skill: read `references/kotlin.md` first.

Everything here is verified against the QALIPSIS sources, not only the published docs.
Where the two disagree, the sources win and the difference is called out.

## Contents

- [Scenario skeleton](#scenario-skeleton)
- [Scenario parameters](#scenario-parameters)
- [Execution profiles](#execution-profiles)
- [Plugin defaults](#plugin-defaults)
- [Step pipeline](#step-pipeline)
- [Verification with Kotest](#verification-with-kotest)
- [Performance assertions on meters](#performance-assertions-on-meters)
- [Joins](#joins)
- [Branching](#branching)
- [Retry and timeout](#retry-and-timeout)
- [Imports cheat sheet](#imports-cheat-sheet)

## Scenario skeleton

```kotlin
package io.aeris.qalipsis.checkout

class CheckoutScenario {

    @Scenario(name = "checkout-journey", description = "Customer checkout journey", version = "1.0")
    fun checkoutJourney(
        @ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,
    ) {
        scenario {
            minionsCount = 200
            profile { stages { /* … */ } }
            netty().defaults { httpConnection { url(baseUrl); keepConnectionAlive = true } }
        }
            .start()
            .returns { ctx -> "payload for ${ctx.minionId}" }
            // … steps …
    }
}
```

- `@Scenario` goes on a function; `name` is kebab-case and becomes the scenario id used by
  `qalipsisRunScenario` and the reports.
- `scenario { }` configures, `.start()` marks the root of the load-injected tree. Only one
  `.start()` per scenario, and only one step directly after it.
- Scenario classes are instantiated by the Micronaut context, so a scenario can also take
  injected beans (for example `objectMapper: ObjectMapper`) as function parameters.

## Scenario parameters

`@ScenarioParameter(key, defaultValue, description)` applies to value parameters of the
`@Scenario` function or of the scenario class constructor: it injects the value and declares the
parameter, so that it can be set when a campaign is configured. Its type comes from the Kotlin
type (`Int`, `Long` → integer, `Double` → decimal, `Boolean`, `Duration`, otherwise string).
Without `defaultValue`, the parameter is required and a missing value fails at startup; an
`Optional<T>` parameter is not required.

A secret is a parameter of type `io.qalipsis.api.scenario.Secret`, without default value. Read
`secret.value` **inside the steps** (request builders, `map { }`…), never while building the
scenario: in QALIPSIS Cloud the secrets of the tenant only reach the factories for a campaign.

```kotlin
class OrdersScenario(
    @ScenarioParameter("jdbc.database") private val database: String,       // required
) {
    @Scenario("orders")
    fun orders(
        @ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") url: String,
        @ScenarioParameter("orders.api-token") apiToken: Secret,             // secret
    ) {
        // … .addHeader("Authorization", "Bearer ${apiToken.value}") inside the request builder
    }
}
```

Values come from `qalipsis.yml`, environment variables (`HTTP_BASE_URL`) or `-c http-base-url=…`
on the command line, in increasing order of precedence.

## Execution profiles

`profile { }` accepts exactly one strategy:

| Strategy | Call | Behaviour |
|---|---|---|
| Immediate | `immediate()` | All minions at once. Default when no profile is set; fine for smoke tests only. |
| Regular | `regular(periodMs = 10, minionsCountProLaunch = 200)` | A fixed batch every period. |
| Accelerating | `faster(periodMs, multiplier, minPeriodMs, minionsCountProLaunch)` | Same batch, shrinking period. |
| Progressive volume | `more(periodMs, minionsCountProLaunchAtStart, multiplier, maxMinionsCountProLaunch)` | Fixed period, growing batch. |
| Time frame | `timeframe(periodInMs, timeFrameInMs)` | Spread all minions over a window. |
| Stages | `stages { stage(…) }` | Plateaus; the usual choice for load tests. |
| User defined | `define { pastPeriodMs, totalMinions, speedFactor -> MinionsStartingLine(…) }` | Anything else. |

### Stages take percentages, not counts

```kotlin
minionsCount = 200
profile {
    stages {                       // optional first argument: completion = CompletionMode.GRACEFUL | HARD
        stage(minionsPercentage = 50.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
        stage(minionsPercentage = 50.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60), resolution = Duration.ofMillis(500))
    }
}
```

`stage()` has two overloads: `Duration`s as above, or milliseconds as `Long`
(`stage(50.0, 15_000, 60_000)`). The first parameter is a **percentage of `minionsCount`** and
QALIPSIS checks at campaign start that the percentages sum to exactly `100.0` — otherwise the
campaign fails with "The sum of the percentages of all execution profile stages should be 100%".
So "two stages of 100 minions" means `minionsCount = 200` plus two 50 % stages.

`resolution` (default 500 ms) is the period between two minion-start ticks inside the ramp-up.
`totalDuration` includes the ramp-up and runs until the next stage starts.

The published documentation describes the stage parameter as a percentage in one paragraph and
as an absolute count in another; the DSL is percentage-based.

## Plugin defaults

Declare each plugin's connection once in `scenario { }` so that steps carry no duplicated
connection settings:

```kotlin
scenario {
    netty().defaults {
        httpConnection { url(baseUrl); keepConnectionAlive = true }
    }
    kafka().defaults { bootstrap(kafkaBootstrap) }
    sql().defaults {
        protocol(Protocol.POSTGRESQL)
        connection { port = jdbcPort; database = jdbcDatabase; username = jdbcUsername; password = jdbcPassword }
    }
}
```

Every OSS plugin exposes `<namespace>().defaults { … }`, always with a connection block and a
`monitoring { }` block. A step overrides a default by repeating only the setting that differs.
`defaults { }` has no `report { }` block — error reporting is a step-level concern.

## Step pipeline

Core steps, all extension functions on a step specification
(`io.qalipsis.api.steps.<name>`):

| Purpose | Steps |
|---|---|
| Produce data | `returns`, `datasource` |
| Transform | `map`, `mapWithContext`, `flatMap`, `flatten`, `collect` |
| Filter | `filter`, `filterNotNull` |
| Side effect | `onEach`, `execute`, `blackHole` |
| Pace | `delay`, `pace`, `constantPace`, `acceleratingPace` |
| Correlate | `innerJoin`, `zip`, `zipLast` |
| Share data | `shelve`, `unshelve`, `unshelveAndDelete` |
| Verify | `verify`, `verifyAndMap`, `validate` |
| Errors | `catchErrors`, `logErrors`, `recover`, `catchExhaustedContext` |
| Group | `stage`, `split`, `pipe`, `singletonPipe` |

Every step is configured either inside its own block (plugin steps) or through `.configure { }`
(core steps):

```kotlin
.verify { … }
.configure {
    name = "verify-order-created"
    timeout(Duration.ofSeconds(5))
    retry(BackoffRetryPolicy(retries = 3, delay = Duration.ofMillis(100), multiplier = 2.0))
    iterate(iterations = 10, period = Duration.ofSeconds(1))
}
```

Names must be unique: they identify the step in reports, in events and meters tags, and in join
references.

## Verification with Kotest

`verify { }` receives the previous step's output and throws to fail the iteration. Use Kotest
matchers, and `assertSoftly` when several checks should all be reported:

```kotlin
.verify { result: HttpResult<String, String> ->
    assertSoftly {
        result.response?.code shouldBe 200
        result.meters.timeToLastByte!! shouldBeLessThan Duration.ofSeconds(1)
        result.response?.body shouldContain "\"status\":\"accepted\""
    }
}
.configure { name = "verify-order-accepted" }
```

`verifyAndMap { }` does the same and transforms the output; `verify { }` passes its input through
unchanged, so the pipeline keeps flowing.

## Performance assertions on meters

`timer`, `counter` and friends (`io.qalipsis.api.meters.steps.*`) publish a meter and can assert
on its distribution at the end of the campaign:

```kotlin
.timer("time-to-last-byte") { _, result -> result.meters.timeToLastByte!! }
.shouldSatisfy { percentile(95.0).isLessThan(Duration.ofMillis(130)) }
```

This is the right place for a latency SLA: `verify { }` fails single iterations, a meter
assertion fails the campaign on the aggregate.

## Joins

`innerJoin` correlates the load-injected branch with a side branch that polls or consumes from
another system:

```kotlin
.innerJoin()
    .using { record -> record.value.orderId }                  // key on this branch
    .on { scenario -> scenario.kafka().consume { … }.flatten(…) } // side branch
    .having { record -> record.value.record.value!!.orderId }  // key on the side branch
    .configure {
        name = "join-order-with-kafka"
        timeout(Duration.ofSeconds(10))
    }
    .filterNotNull()
```

Two different timeouts matter here, and confusing them produces a scenario that fails for the
wrong reason:

| Setting | Meaning | Default |
|---|---|---|
| `timeout(…)` in `.configure { }` | how long this step waits for the counterpart record before the iteration fails | no timeout — set it, 10 s unless the user knows better |
| `cacheTimeout` on the join specification | how long an unmatched record from the side branch is kept in the join's cache (`expireAfterWrite`) | `Duration.ZERO`, meaning no expiry |

Raise `cacheTimeout` only when the side branch runs far ahead of the load branch and its records
would otherwise pile up in memory.

`.on("<step-name>")` reuses an already declared step instead of declaring one inline. Steps that
poll or consume are singletons: one minion drives them and their records are distributed to all
the others.

## Branching

`split { }` sends the same output to several branches that all receive every minion, which keeps
one failing verification from hiding another:

```kotlin
.map { it.input }
.split { verifyInKafka() }   // branch 1
.verifyInDatabase()          // branch 2
```

A branch declared on the scenario itself (`myScenario.returns { … }`, without `.start()`) is
visited by a single minion — the place for pollers and reference-data loaders.

## Retry and timeout

`NoRetryPolicy` is the default. `BackoffRetryPolicy(retries, delay, multiplier, maxDelay)` is
available on the scenario (`retryPolicy(…)`) or per step (`retry(…)`). Once the attempts are
exhausted the context is marked exhausted and only error-processing steps run.

## Imports cheat sheet

```kotlin
import io.qalipsis.api.annotations.ScenarioParameter
import io.qalipsis.api.scenario.Secret
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.filterNotNull
import io.qalipsis.api.steps.innerJoin
import io.qalipsis.api.steps.map
import io.qalipsis.api.steps.returns
import io.qalipsis.api.steps.verify
import io.qalipsis.api.meters.steps.timer
import java.time.Duration
```

Plugin namespaces, steps and `defaults` each need their own import, for example
`io.qalipsis.plugins.netty.netty`, `io.qalipsis.plugins.netty.http.http` and
`io.qalipsis.plugins.netty.configuration.defaults`. Kotlin cannot find these by inference — a
missing `configuration.defaults` import is the most common compilation failure.
