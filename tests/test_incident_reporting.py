import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from run_incident_drill import IncidentResult, calculate_durations, find_alert_event, render_report  # noqa: E402


def test_incident_duration_calculation_and_report():
    result = IncidentResult(
        incident_id="INC-TEST",
        status="completed",
        failure_mode="unavailable",
        injected_at="2026-07-02T12:00:00+00:00",
        detected_at="2026-07-02T12:00:42+00:00",
        recovery_started_at="2026-07-02T12:00:45+00:00",
        service_healthy_at="2026-07-02T12:00:57+00:00",
        alert_resolved_at="2026-07-02T12:01:07+00:00",
        mttd_seconds=None,
        service_recovery_seconds=None,
        mttr_seconds=None,
        alert_resolution_lag_seconds=None,
        alert_name="SyntheticAvailabilityDown",
        notes=[],
    )
    calculate_durations(result)
    assert result.mttd_seconds == 42.0
    assert result.service_recovery_seconds == 12.0
    assert result.mttr_seconds == 67.0
    assert result.alert_resolution_lag_seconds == 10.0
    report = render_report(result)
    assert "42.000 seconds" in report
    assert "67.000 seconds" in report
    assert "Root Cause" in report


def test_find_alert_event_matches_name_and_lifecycle_status():
    event = {
        "received_at": "2026-07-02T12:00:42+00:00",
        "payload": {
            "status": "firing",
            "alerts": [{"labels": {"alertname": "SyntheticAvailabilityDown"}}],
        },
    }
    assert find_alert_event([event], "SyntheticAvailabilityDown", "firing") == event
    assert find_alert_event([event], "SyntheticAvailabilityDown", "resolved") is None
