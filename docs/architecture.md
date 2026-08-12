# Monitoring Architecture

```mermaid
flowchart LR
    user[User or k6 traffic] --> app[Instrumented FastAPI service]
    blackbox[Prometheus Blackbox Exporter] -->|HTTP synthetic probe| app
    prometheus[Prometheus] -->|scrape application metrics| app
    prometheus -->|scrape probe metrics| blackbox
    prometheus -->|recording and alert rules| alertmanager[Alertmanager]
    alertmanager -->|critical warning info webhooks| sink[Local alert sink]
    grafana[Grafana] -->|PromQL| prometheus
    drill[Incident drill] -->|inject and recover failure| app
    drill -->|read alerts and probe state| sink
    drill --> prometheus
```

## Design Decisions

### User-centered availability

The synthetic probe is independent of the application's internal metrics endpoint. This prevents a process from reporting itself as healthy when the externally visible readiness path is failing.

### RED and USE coverage

The app exposes request rate, error count, duration histograms, active requests, worker capacity, worker utilization, and queue depth. Recording rules transform raw series into stable operational queries used by dashboards and alerts.

### Alert lifecycle

Prometheus evaluates conditions and sends alerts to Alertmanager. Alertmanager groups duplicate events, applies severity routing, inhibits derivative symptoms during a confirmed outage, and sends firing and resolved webhook events to the local alert sink.

### Controlled fault injection

The administrative failure endpoint supports latency, errors, worker saturation, and unavailability. It is protected by a local lab key and is not intended as a production control plane.

### Evidence-based incident drills

The drill records injection, notification, remediation, synthetic recovery, and resolved-notification timestamps. It calculates MTTD, service recovery time, end-to-end MTTR, and alert-resolution lag, then writes JSON evidence and a Markdown post-incident report.
