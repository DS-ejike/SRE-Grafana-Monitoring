import json
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parents[1]


def load_yaml(relative_path: str):
    return yaml.safe_load((BASE / relative_path).read_text())


def all_rules(relative_path: str):
    config = load_yaml(relative_path)
    return [rule for group in config["groups"] for rule in group["rules"]]


def test_prometheus_scrapes_application_and_synthetic_probe():
    config = load_yaml("prometheus/prometheus.yml")
    jobs = {job["job_name"]: job for job in config["scrape_configs"]}
    assert "observed-app" in jobs
    assert "blackbox-http" in jobs
    assert jobs["blackbox-http"]["metrics_path"] == "/probe"
    assert "http://app:8000/health/ready" in jobs["blackbox-http"]["static_configs"][0]["targets"]


def test_recording_rules_cover_golden_signals():
    names = {rule["record"] for rule in all_rules("prometheus/recording-rules.yml")}
    assert {
        "service:http_requests:rate5m",
        "service:http_errors:ratio_rate5m",
        "service:http_request_duration_seconds:p95_rate5m",
        "service:worker_saturation:ratio",
        "service:worker_queue_depth:max5m",
        "service:synthetic_availability:ratio5m",
    }.issubset(names)


def test_slo_rules_define_objectives_compliance_and_burn_rates():
    names = {rule["record"] for rule in all_rules("prometheus/slo-rules.yml")}
    assert {
        "service:slo_availability:objective",
        "service:slo_availability:compliance30d",
        "service:slo_availability:error_budget_remaining30d",
        "service:slo_availability:burn_rate5m",
        "service:slo_availability:burn_rate1h",
        "service:slo_latency:compliance30d",
        "service:slo_success:compliance30d",
    }.issubset(names)


def test_alerts_have_three_severity_tiers_and_runbooks():
    rules = all_rules("prometheus/alerts.yml")
    severities = {rule["labels"]["severity"] for rule in rules}
    assert severities == {"critical", "warning", "info"}
    assert all("runbook_url" in rule["annotations"] for rule in rules)


def test_alertmanager_has_grouping_routing_and_inhibition():
    config = load_yaml("alertmanager/alertmanager.yml")
    assert {"service", "alertname", "severity"}.issubset(set(config["route"]["group_by"]))
    receivers = {receiver["name"] for receiver in config["receivers"]}
    assert {"critical-webhook", "warning-webhook", "info-webhook"}.issubset(receivers)
    assert len(config["inhibit_rules"]) >= 3
    outage_rule = config["inhibit_rules"][0]
    assert 'alertname="SyntheticAvailabilityDown"' in outage_rule["source_matchers"]
    assert "service" in outage_rule["equal"]


def test_grafana_dashboard_is_valid_json_and_contains_required_panels():
    dashboard = json.loads((BASE / "grafana/dashboards/observed-app-dashboard.json").read_text())
    titles = {panel["title"] for panel in dashboard["panels"]}
    assert {
        "30-Day Availability SLO",
        "Availability Error Budget Remaining",
        "Traffic",
        "P95 Latency",
        "HTTP Error Ratio",
        "Worker Saturation",
        "Synthetic Availability",
        "Availability Burn Rate",
    }.issubset(titles)
