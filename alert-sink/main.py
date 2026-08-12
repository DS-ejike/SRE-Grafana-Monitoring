import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from prometheus_client import Counter, CONTENT_TYPE_LATEST, generate_latest
from fastapi.responses import Response

app = FastAPI(title="Local Alert Sink", version="1.0.0")
DATA_FILE = Path(os.getenv("ALERT_DATA_FILE", "/data/alerts.jsonl"))
LOCK = threading.Lock()
NOTIFICATIONS = Counter(
    "alert_sink_notifications_total",
    "Alertmanager webhook notifications received",
    ["severity", "status"],
)


def read_events() -> list[dict[str, Any]]:
    if not DATA_FILE.exists():
        return []
    with LOCK:
        return [json.loads(line) for line in DATA_FILE.read_text().splitlines() if line.strip()]


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/alerts")
def alerts():
    return {"events": read_events()}


@app.delete("/alerts")
def clear_alerts():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        DATA_FILE.write_text("")
    return {"status": "cleared"}


@app.post("/alerts/{severity}")
def receive_alert(severity: str, payload: dict[str, Any]):
    received_at = datetime.now(timezone.utc).isoformat()
    event = {"received_at": received_at, "receiver_severity": severity, "payload": payload}
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LOCK:
        with DATA_FILE.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event) + "\n")
    NOTIFICATIONS.labels(severity=severity, status=payload.get("status", "unknown")).inc()
    return {"status": "accepted", "received_at": received_at}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
