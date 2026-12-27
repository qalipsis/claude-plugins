"""Behaviour of evals/check_output.py — the static checks behind the acceptance criteria."""

import json
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
CHECKER = REPO / "evals" / "check_output.py"

GOOD_SCENARIO = '''
package io.aeris.qalipsis.checkout

import io.kotest.matchers.shouldBe
import io.qalipsis.api.annotations.ScenarioParameter
import io.qalipsis.api.annotations.Scenario
import io.qalipsis.api.executionprofile.stages
import io.qalipsis.api.scenario.scenario
import io.qalipsis.api.steps.verify
import io.netty.handler.codec.http.HttpMethod
import io.qalipsis.plugins.netty.configuration.defaults
import io.qalipsis.plugins.netty.http.spec.closeHttp
import io.qalipsis.plugins.netty.http.spec.http
import io.qalipsis.plugins.netty.netty
import java.time.Duration

class CheckoutScenario {
    @Scenario(name = "checkout-journey", description = "d", version = "1.0")
    fun checkoutJourney(
        @ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,
    ) {
        scenario {
            minionsCount = 200
            profile {
                stages {
                    stage(minionsPercentage = 50.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
                    stage(minionsPercentage = 50.0, rampUpDuration = Duration.ofSeconds(15), totalDuration = Duration.ofSeconds(60))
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
            .netty().http {
                name = "list-cart"
                request { _, _ -> simple(HttpMethod.GET, "/api/cart") }
            }
            .verify { result -> result.response?.statusCode shouldBe 200 }
            .configure { name = "verify-cart" }
            .netty().closeHttp("list-cart")
    }
}
'''

GOOD_YML = '''
http:
  base-url: http://localhost:8080
report:
  export:
    console-live:
      enabled: true
    html:
      enabled: true
      folder: ./build/reports/qalipsis/html
'''


def check(tmp_path, scenario=GOOD_SCENARIO, yml=GOOD_YML, *args):
    scenario_file = tmp_path / "CheckoutScenario.kt"
    scenario_file.write_text(scenario)
    paths = [str(scenario_file)]
    if yml is not None:
        yml_file = tmp_path / "qalipsis.yml"
        yml_file.write_text(yml)
        paths += ["--yml", str(yml_file)]
    process = subprocess.run(
        [sys.executable, str(CHECKER), *paths, "--json", *args], capture_output=True, text=True
    )
    assert process.stdout, process.stderr
    return json.loads(process.stdout)


def failed_checks(report):
    return {name for name, result in report["checks"].items() if not result["passed"]}


def test_a_conforming_scenario_passes_every_check(tmp_path):
    report = check(tmp_path)
    assert failed_checks(report) == set(), report["checks"]
    assert report["passed"] is True


def test_detects_the_http_plugin_that_no_longer_exists(tmp_path):
    scenario = GOOD_SCENARIO.replace(".netty().http {", ".httpApache().http {")
    assert "netty-http-plugin" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_an_http_connection_that_is_not_kept_alive(tmp_path):
    scenario = GOOD_SCENARIO.replace("keepConnectionAlive = true", "keepConnectionAlive = false")
    assert "http-connection-kept-alive" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_redundant_monitoring_blocks(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        'name = "list-cart"', 'name = "list-cart"\n                monitoring { all() }'
    )
    assert "no-redundant-monitoring" in failed_checks(check(tmp_path, scenario=scenario))


def test_accepts_a_commented_opt_out(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        'name = "list-cart"',
        'name = "list-cart"\n                // Meters off: polling step would flood the TSDB.'
        '\n                monitoring { meters = false }',
    )
    assert "no-redundant-monitoring" not in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_connection_settings_duplicated_in_a_step(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        'name = "list-cart"', 'name = "list-cart"\n                connect { url(baseUrl) }'
    )
    assert "connection-declared-once" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_assertions_that_are_not_kotest(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        "import io.kotest.matchers.shouldBe", "import assertk.assertThat"
    ).replace("result.response?.code shouldBe 200", "assertThat(result.response?.code).isEqualTo(200)")
    assert "kotest-assertions-only" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_stage_percentages_that_do_not_sum_to_100(tmp_path):
    scenario = GOOD_SCENARIO.replace("minionsPercentage = 50.0", "minionsPercentage = 100.0")
    assert "stage-percentages-sum-to-100" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_a_hard_coded_url_or_credential(tmp_path):
    scenario = GOOD_SCENARIO.replace("url(baseUrl)", 'url("https://prod.example.com")')
    assert "no-hard-coded-endpoints" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_steps_without_a_name(tmp_path):
    scenario = GOOD_SCENARIO.replace('                name = "list-cart"\n', "")
    assert "every-step-named" in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_a_property_without_default_missing_from_the_yml(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        '@ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,',
        '@ScenarioParameter("http.base-url", defaultValue = "http://localhost:8080") baseUrl: String,\n'
        '        @ScenarioParameter("shop.tenant") tenant: String,',
    )
    report = check(tmp_path, scenario=scenario, yml="report:\n  export:\n    html:\n      enabled: true\n")
    assert "properties-match-yml" in failed_checks(report)
    assert "shop.tenant" in report["checks"]["properties-match-yml"]["detail"]
    assert "http.base-url" not in report["checks"]["properties-match-yml"]["detail"]


def test_detects_an_empty_export_section(tmp_path):
    yml = GOOD_YML + "\nevents:\n  export:\n    enabled: true\n"
    assert "no-export-without-target" in failed_checks(check(tmp_path, yml=yml))


def test_requires_console_live_to_be_set_explicitly_when_not_used(tmp_path):
    yml = "http:\n  base-url: http://localhost:8080\nreport:\n  export:\n    junit:\n      enabled: true\n"
    assert "console-live-explicit" in failed_checks(check(tmp_path, yml=yml))


def test_runs_without_a_yml_and_skips_the_yml_checks(tmp_path):
    report = check(tmp_path, yml=None)
    assert "properties-match-yml" not in report["checks"]
    assert report["passed"] is True


def test_detects_a_defaults_block_without_its_configuration_import(tmp_path):
    scenario = GOOD_SCENARIO.replace("import io.qalipsis.plugins.netty.configuration.defaults\n", "")
    assert "defaults-imports-present" in failed_checks(check(tmp_path, scenario=scenario))


def test_accepts_defaults_blocks_whose_imports_are_present(tmp_path):
    assert "defaults-imports-present" not in failed_checks(check(tmp_path))


def opt_out_scenario(comment):
    # A long KDoc before the opt-out shifts the offsets between the original and the comment-free code.
    kdoc = "/**\n" + " * Documentation line.\n" * 40 + " */\n"
    return kdoc + GOOD_SCENARIO.replace(
        'name = "list-cart"', f'name = "list-cart"\n{comment}                monitoring {{ meters = false }}'
    )


def test_a_commented_opt_out_passes_whatever_comes_before_it_in_the_file(tmp_path):
    scenario = opt_out_scenario("                // Meters off: polling would flood the TSDB.\n")
    assert "opt-outs-are-commented" not in failed_checks(check(tmp_path, scenario=scenario))


def test_detects_an_opt_out_without_a_comment(tmp_path):
    assert "opt-outs-are-commented" in failed_checks(check(tmp_path, scenario=opt_out_scenario("")))


def test_a_url_as_the_default_of_a_property_is_not_hard_coded(tmp_path):
    scenario = GOOD_SCENARIO.replace("http://localhost:8080", "https://orders.example.com/api/v2")
    assert "no-hard-coded-endpoints" not in failed_checks(check(tmp_path, scenario=scenario))


def test_an_xml_namespace_identifier_is_not_an_endpoint(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        "url(baseUrl)", 'url(baseUrl)\n// \n            val ns = "http://schemas.xmlsoap.org/soap/envelope/"',
    )
    assert "no-hard-coded-endpoints" not in failed_checks(check(tmp_path, scenario=scenario))


def test_an_inlined_secret_is_detected_but_a_token_url_is_not_a_secret(tmp_path):
    inlined = check(tmp_path, yml=GOOD_YML + "\noauth:\n  client-secret: hunter2\n")
    assert "secrets-are-placeholders" in failed_checks(inlined)
    token_url = check(tmp_path, yml=GOOD_YML + "\noauth:\n  token-url: https://auth.acme.io\n  client-secret: ${OAUTH_SECRET}\n")
    assert "secrets-are-placeholders" not in failed_checks(token_url)


def test_per_eval_expectations_are_reported_under_their_own_name(tmp_path):
    scenario_file = tmp_path / "S.kt"
    scenario_file.write_text(GOOD_SCENARIO)
    process = subprocess.run(
        [sys.executable, str(CHECKER), str(scenario_file), "--json",
         "--expect", "ac2-status=shouldBe 200", "--expect", "ac2-other=shouldBe 999",
         "--forbid", 'ac1-assets=\\.js"', "--forbid", "ac1-cart=/api/cart"],
        capture_output=True, text=True,
    )
    checks = json.loads(process.stdout)["checks"]
    assert checks["ac2-status"]["passed"] and not checks["ac2-other"]["passed"]
    assert checks["ac1-assets"]["passed"] and not checks["ac1-cart"]["passed"]


def test_a_comment_that_mentions_secrets_is_not_an_inlined_secret(tmp_path):
    yml = GOOD_YML + "\n# One entry per @ScenarioParameter of the scenario. No secrets: the API key comes from the environment.\n"
    assert "secrets-are-placeholders" not in failed_checks(check(tmp_path, yml=yml))


def test_the_oasis_ws_security_namespaces_are_xml_identifiers_not_endpoints(tmp_path):
    scenario = GOOD_SCENARIO.replace(
        "url(baseUrl)",
        'url(baseUrl)\n            val wsse = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"',
    )
    assert "no-hard-coded-endpoints" not in failed_checks(check(tmp_path, scenario=scenario))


def test_the_name_of_the_header_that_carries_an_api_key_is_not_a_secret(tmp_path):
    yml = GOOD_YML + "\\norders:\\n  api-key: ${ORDERS_API_KEY}\\n  api-key-header: X-API-Key\\n".replace("\\n", "\n")
    assert "secrets-are-placeholders" not in failed_checks(check(tmp_path, yml=yml))
    leaking = GOOD_YML + "\norders:\n  api-key: abc123\n  api-key-header: X-API-Key\n"
    assert "secrets-are-placeholders" in failed_checks(check(tmp_path, yml=leaking))


def test_the_default_wcf_namespace_tempuri_org_is_an_xml_identifier_not_an_endpoint(tmp_path):
    """Sonnet eval 17 (run 20261020-114427): a SOAP envelope with xmlns='http://tempuri.org/', the namespace .NET services use by default."""
    scenario = GOOD_SCENARIO.replace("url(baseUrl)", 'url(baseUrl)\n            val ns = "http://tempuri.org/"')
    assert "no-hard-coded-endpoints" not in failed_checks(check(tmp_path, scenario=scenario))


# --- Declarative scenarios -------------------------------------------------------------------

GOOD_YAML = '''
qalipsis: 1
scenario:
  name: checkout-journey
  minionsCount: 200
  profile:
    stages:
      stages:
        - { minionsPercentage: 50, rampUp: 15s, total: 60s }
        - { minionsPercentage: 50, rampUp: 15s, total: 60s }
  configuration:
    http.base-url: { default: "http://localhost:8080" }
    shop.tenant: { description: Tenant of the shop }
    shop.password: { secret: true }
  defaults:
    netty:
      httpConnection: { url: "{{ config('http.base-url') }}", keepConnectionAlive: true }
load:
  - netty.http:
      name: list-cart
      request:
        uri: /api/cart
        headers: { authorization: "Basic {{ base64(config('shop.tenant') + ':' + secret('shop.password')) }}" }
  - verify: { name: verify-cart, that: input.response.statusCode == 200 }
  - netty.httpWith: { name: create-order, step: list-cart, request: { method: POST, uri: /api/orders } }
  - verify: { name: verify-order, that: input.response.statusCode == 201 }
  - netty.closeHttp: { name: close-list-cart, step: list-cart }
'''

GOOD_YAML_YML = '''
shop:
  tenant: ${SHOP_TENANT}
qalipsis:
  secrets:
    shop.password: ${SHOP_PASSWORD}
report:
  export:
    console-live:
      enabled: false
    html:
      enabled: true
'''


def check_yaml(tmp_path, scenario=GOOD_YAML, yml=GOOD_YAML_YML):
    scenario_file = tmp_path / "checkout-journey.yaml"
    scenario_file.write_text(scenario)
    paths = [str(scenario_file)]
    if yml is not None:
        yml_file = tmp_path / "qalipsis.yml"
        yml_file.write_text(yml)
        paths += ["--yml", str(yml_file)]
    process = subprocess.run([sys.executable, str(CHECKER), *paths, "--json"], capture_output=True, text=True)
    assert process.stdout, process.stderr
    return json.loads(process.stdout)


def test_a_conforming_declarative_scenario_passes_every_check(tmp_path):
    report = check_yaml(tmp_path)
    assert failed_checks(report) == set(), report["checks"]


def test_a_declarative_scenario_must_match_the_schema(tmp_path):
    scenario = GOOD_YAML.replace("netty.httpWith:", "netty.httpWithout:")
    assert "matches-schema" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_a_second_netty_http_to_the_default_server(tmp_path):
    scenario = GOOD_YAML.replace("netty.httpWith: { name: create-order, step: list-cart,", "netty.http: { name: create-order,")
    assert "http-connection-reused" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_an_http_connection_that_is_never_closed(tmp_path):
    scenario = GOOD_YAML.replace("  - netty.closeHttp: { name: close-list-cart, step: list-cart }\n", "")
    assert "http-connections-closed" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_a_declarative_http_connection_not_kept_alive(tmp_path):
    scenario = GOOD_YAML.replace("keepConnectionAlive: true", "keepConnectionAlive: false")
    assert "http-connection-kept-alive" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_a_connection_repeated_in_a_declarative_step(tmp_path):
    scenario = GOOD_YAML.replace(
        "      name: list-cart\n",
        "      name: list-cart\n      connect: { url: \"{{ config('http.base-url') }}\", keepConnectionAlive: true }\n",
    )
    assert "connection-declared-once" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_unnamed_and_duplicated_declarative_steps(tmp_path):
    scenario = GOOD_YAML.replace("name: verify-order,", "").replace("name: create-order", "name: list-cart")
    failed = failed_checks(check_yaml(tmp_path, scenario=scenario))
    assert {"every-step-named", "step-names-unique"} <= failed


def test_detects_redundant_and_uncommented_declarative_monitoring(tmp_path):
    redundant = GOOD_YAML.replace("      name: list-cart\n", "      name: list-cart\n      monitoring: { events: true, meters: true }\n")
    assert "no-redundant-monitoring" in failed_checks(check_yaml(tmp_path, scenario=redundant))
    uncommented = GOOD_YAML.replace("      name: list-cart\n", "      name: list-cart\n      monitoring: { meters: false }\n")
    assert "opt-outs-are-commented" in failed_checks(check_yaml(tmp_path, scenario=uncommented))
    commented = GOOD_YAML.replace(
        "      name: list-cart\n", "      name: list-cart\n      # Meters off: polling.\n      monitoring: { meters: false }\n"
    )
    assert "opt-outs-are-commented" not in failed_checks(check_yaml(tmp_path, scenario=commented))


def test_detects_a_declarative_scenario_without_verification(tmp_path):
    scenario = GOOD_YAML.replace("  - verify: { name: verify-cart, that: input.response.statusCode == 200 }\n", "") \
        .replace("  - verify: { name: verify-order, that: input.response.statusCode == 201 }\n", "")
    assert "verification-present" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_declarative_stage_percentages_not_summing_to_100(tmp_path):
    scenario = GOOD_YAML.replace("- { minionsPercentage: 50, rampUp: 15s, total: 60s }\n        - ", "- ", 1)
    assert "stage-percentages-sum-to-100" in failed_checks(check_yaml(tmp_path, scenario=scenario))


def test_detects_a_hard_coded_endpoint_and_a_secret_not_declared_secret(tmp_path):
    scenario = GOOD_YAML.replace("\"{{ config('http.base-url') }}\"", "\"https://shop.acme.io\"") \
        .replace("shop.password: { secret: true }", "shop.password: { default: changeit }")
    failed = failed_checks(check_yaml(tmp_path, scenario=scenario))
    assert {"no-hard-coded-endpoints", "secrets-declared-secret"} <= failed


def test_detects_configuration_values_missing_from_the_yml(tmp_path):
    yml = GOOD_YAML_YML.replace("shop:\n  tenant: ${SHOP_TENANT}\n", "").replace("    shop.password: ${SHOP_PASSWORD}\n", "")
    report = check_yaml(tmp_path, yml=yml)
    assert "configuration-matches-yml" in failed_checks(report)
    assert "shop.tenant" in report["checks"]["configuration-matches-yml"]["detail"]
    assert "qalipsis.secrets.shop.password" in report["checks"]["configuration-matches-yml"]["detail"]
