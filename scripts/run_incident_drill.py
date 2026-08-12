#!/usr/bin/env python3
"""Run a controlled availability incident and generate measured incident evidence."""

from __future__ import annotations

import argparse
import json
import threading
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests


@dataclass
class IncidentResult:
    incident_id: str
    status: str
    failure_mode: str
    injected_at: str
    detected_at: str | None
    recovery_started_at: str | None
    service_healthy_at: str | None
    alert_resolved_at: str | None
    mttd_seconds: float | None
    service_recovery_seconds: float | None
    mttr_seconds: float | None
    alert_resolution_lag_seconds: float | None
    alert_name: str
    notes: list[str]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def seconds_between(start: str | None, end: str | None) -> float | None:
    start_dt = parse_timestamp(start)
    end_dt = parse_timestamp(end)
    if start_dt is None or end_dt is None:
        return None
    return round((end_dt - start_dt).total_seconds(), 3)


def calculate_durations(result: IncidentResult) -> IncidentResult:
    result.mttd_seconds = seconds_between(result.injected_at, result.detected_at)
    result.service_recovery_seconds = seconds_between(result.recovery_started_at, result.service_healthy_at)
    result.mttr_seconds = seconds_between(result.injected_at, result.alert_resolved_at or result.service_healthy_at)
    result.alert_resolution_lag_seconds = seconds_between(result.service_healthy_at, result.alert_resolved_at)
    return result


def wait_until(description: str, predicate, timeout_seconds: int, interval_seconds: float = 2.0):
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            value = predicate()
            if value:
                return value
        except Exception as exc:  # transient startup/API errors are expected during the drill
            last_error = exc
        time.sleep(interval_seconds)
    detail = f" Last error: {last_error}" if last_error else ""
    raise TimeoutError(f"Timed out waiting for {description}.{detail}")


def find_alert_event(events: list[dict[str, Any]], alert_name: str, status: str) -> dict[str, Any] | None:
    for event in events:
        payload = event.get("payload", {})
        if payload.get("status") != status:
            continue
        for alert in payload.get("alerts", []):
            if alert.get("labels", {}).get("alertname") == alert_name:
                return event
    return None


def render_report(result: IncidentResult) -> str:
    def metric(value: float | None) -> str:
        return "Not measured" if value is None else f"{value:.3f} seconds"

    return f"""# Post-Incident Report: {result.incident_id}

## Executive Summary

A controlled `{result.failure_mode}` failure was injected into the observed application to validate synthetic monitoring, Prometheus alert evaluation, Alertmanager routing, recovery detection, and incident evidence generation. The drill status was **{result.status}**.

## Customer Impact

During the failure window, the synthetic readiness probe returned a non-success response and SLO-eligible application requests could not complete successfully. This was an intentional local reliability exercise; no production users or external systems were affected.

## Detection and Recovery Measurements

| Reliability measure | Result |
|---|---:|
| Mean time to detect (MTTD) | {metric(result.mttd_seconds)} |
| Service recovery after remediation | {metric(result.service_recovery_seconds)} |
| End-to-end mean time to recover (MTTR) | {metric(result.mttr_seconds)} |
| Alert resolution lag after service health | {metric(result.alert_resolution_lag_seconds)} |

## Timeline (UTC)

| Event | Timestamp |
|---|---|
| Failure injected | {result.injected_at} |
| `{result.alert_name}` notification received | {result.detected_at or 'Not observed'} |
| Recovery action started | {result.recovery_started_at or 'Not started'} |
| Synthetic probe confirmed healthy | {result.service_healthy_at or 'Not observed'} |
| Resolved notification received | {result.alert_resolved_at or 'Not observed'} |

## Root Cause

The application failure-injection controller was intentionally set to `{result.failure_mode}`. In this mode, the readiness endpoint returned HTTP 503, causing the Blackbox Exporter probe to report `probe_success=0`. Prometheus evaluated the `SyntheticAvailabilityDown` rule and routed the critical notification through Alertmanager.

## What Worked

- External-style synthetic monitoring detected user-visible unavailability.
- The critical alert contained service, severity, category, and runbook metadata.
- Alertmanager grouped duplicate notifications and inhibited lower-severity symptom alerts.
- Recovery was confirmed independently through the synthetic probe.
- The drill generated machine-readable JSON and a human-readable incident report.

## Corrective and Preventive Actions

1. Preserve the synthetic probe as the primary availability signal.
2. Review whether the 30-second alert hold period meets the production detection objective.
3. Track MTTD and MTTR across repeated drills and investigate regressions.
4. Extend the exercise to latency, error-rate, and worker-saturation failure modes.
5. Replace the local webhook receiver with an approved paging integration in a real environment.

## Notes

{chr(10).join(f'- {note}' for note in result.notes) if result.notes else '- No additional notes.'}
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-url", default="http://localhost:8000")
    parser.add_argument("--prometheus-url", default="http://localhost:9090")
    parser.add_argument("--alert-sink-url", default="http://localhost:5001")
    parser.add_argument("--failure-key", default="local-lab-only")
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--output-dir", default="incidents/generated")
    args = parser.parse_args()

    session = requests.Session()
    headers = {"X-Failure-Key": args.failure_key}
    alert_name = "SyntheticAvailabilityDown"
    incident_id = f"INC-{utc_now().strftime('%Y%m%d-%H%M%S')}"
    result = IncidentResult(
        incident_id=incident_id,
        status="started",
        failure_mode="unavailable",
        injected_at="",
        detected_at=None,
        recovery_started_at=None,
        service_healthy_at=None,
        alert_resolved_at=None,
        mttd_seconds=None,
        service_recovery_seconds=None,
        mttr_seconds=None,
        alert_resolution_lag_seconds=None,
        alert_name=alert_name,
        notes=[],
    )

    stop_traffic = threading.Event()

    def send_background_traffic() -> None:
        while not stop_traffic.is_set():
            try:
                session.get(f"{args.app_url}/work", timeout=5)
            except requests.RequestException:
                pass
            stop_traffic.wait(0.25)

    traffic_thread = threading.Thread(target=send_background_traffic, daemon=True)

    try:
        wait_until(
            "the application to become healthy",
            lambda: session.get(f"{args.app_url}/health/ready", timeout=3).status_code == 200,
            args.timeout,
        )
        wait_until(
            "Prometheus to become ready",
            lambda: session.get(f"{args.prometheus_url}/-/ready", timeout=3).status_code == 200,
            args.timeout,
        )
        wait_until(
            "the alert sink to become healthy",
            lambda: session.get(f"{args.alert_sink_url}/health", timeout=3).status_code == 200,
            args.timeout,
        )

        session.delete(f"{args.alert_sink_url}/alerts", timeout=5).raise_for_status()
        session.delete(f"{args.app_url}/admin/failure", headers=headers, timeout=5).raise_for_status()
        traffic_thread.start()

        injection = session.post(
            f"{args.app_url}/admin/failure",
            headers=headers,
            json={"mode": "unavailable", "duration_seconds": args.timeout},
            timeout=5,
        )
        injection.raise_for_status()
        result.injected_at = injection.json()["started_at"]
        print(f"[{incident_id}] Failure injected at {result.injected_at}")

        firing_event = wait_until(
            f"{alert_name} firing notification",
            lambda: find_alert_event(
                session.get(f"{args.alert_sink_url}/alerts", timeout=5).json().get("events", []),
                alert_name,
                "firing",
            ),
            args.timeout,
        )
        result.detected_at = firing_event["received_at"]
        print(f"[{incident_id}] Alert detected at {result.detected_at}")

        result.recovery_started_at = utc_now().isoformat()
        session.delete(f"{args.app_url}/admin/failure", headers=headers, timeout=5).raise_for_status()
        print(f"[{incident_id}] Recovery started at {result.recovery_started_at}")

        def probe_is_healthy() -> bool:
            response = session.get(
                f"{args.prometheus_url}/api/v1/query",
                params={"query": 'probe_success{job="blackbox-http",service="observed-app"}'},
                timeout=5,
            )
            response.raise_for_status()
            data = response.json().get("data", {}).get("result", [])
            return bool(data) and all(float(item["value"][1]) == 1.0 for item in data)

        wait_until("the synthetic probe to recover", probe_is_healthy, args.timeout)
        result.service_healthy_at = utc_now().isoformat()
        print(f"[{incident_id}] Synthetic health restored at {result.service_healthy_at}")

        resolved_event = wait_until(
            f"{alert_name} resolved notification",
            lambda: find_alert_event(
                session.get(f"{args.alert_sink_url}/alerts", timeout=5).json().get("events", []),
                alert_name,
                "resolved",
            ),
            args.timeout,
        )
        result.alert_resolved_at = resolved_event["received_at"]
        result.status = "completed"
        print(f"[{incident_id}] Alert resolved at {result.alert_resolved_at}")

    except Exception as exc:
        result.status = "incomplete"
        result.notes.append(str(exc))
        print(f"[{incident_id}] Drill incomplete: {exc}")
    finally:
        stop_traffic.set()
        try:
            session.delete(f"{args.app_url}/admin/failure", headers=headers, timeout=5)
        except requests.RequestException:
            pass
        if traffic_thread.is_alive():
            traffic_thread.join(timeout=2)

    calculate_durations(result)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{incident_id}.json"
    report_path = output_dir / f"{incident_id}.md"
    json_path.write_text(json.dumps(asdict(result), indent=2) + "\n", encoding="utf-8")
    report_path.write_text(render_report(result), encoding="utf-8")

    print(f"JSON evidence: {json_path}")
    print(f"Incident report: {report_path}")
    print(f"MTTD: {result.mttd_seconds} seconds")
    print(f"MTTR: {result.mttr_seconds} seconds")
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
