# Project 2: Production-Style SRE Monitoring with Grafana and Prometheus

## Objective

This project is a free, local reliability-engineering lab that monitors an instrumented FastAPI service with Prometheus, Grafana, Alertmanager, and the Prometheus Blackbox Exporter. It goes beyond basic dashboards by defining service-level indicators and objectives, implementing golden-signal monitoring, routing alerts by severity, suppressing duplicate symptoms, injecting controlled failures, and measuring incident detection and recovery.

## Portfolio Value

The project demonstrates the ability to:

- Define measurable SLIs, SLOs, error budgets, and burn-rate alerts.
- Instrument latency, traffic, errors, active work, worker capacity, and queue pressure.
- Perform synthetic availability testing independently of application self-reporting.
- Configure Prometheus recording and alerting rules as code.
- Implement Alertmanager grouping, deduplication, severity routing, and inhibition.
- Execute a repeatable failure-injection exercise.
- Calculate MTTD, service recovery time, MTTR, and alert-resolution lag.
- Produce a runbook and generated post-incident report.
- Validate observability code and configuration in CI/CD.

## Architecture

```mermaid
flowchart LR
    traffic[User or k6 traffic] --> app[Instrumented FastAPI service]
    blackbox[Blackbox Exporter] -->|synthetic HTTP probe| app
    prometheus[Prometheus] -->|scrape app metrics| app
    prometheus -->|scrape probe metrics| blackbox
    prometheus -->|alerts| alertmanager[Alertmanager]
    alertmanager -->|severity webhooks| sink[Local alert sink]
    grafana[Grafana] --> prometheus
    drill[Incident drill] -->|inject/recover| app
    drill -->|measure alert lifecycle| prometheus
    drill --> sink
```

Detailed design: [`docs/architecture.md`](docs/architecture.md)

## Free and Open-Source Tooling

| Component | Purpose |
|---|---|
| FastAPI + Prometheus client | Sample application and custom instrumentation |
| Prometheus | Time-series collection, recording rules, SLO calculations, alert evaluation |
| Grafana OSS | Dashboards as code |
| Alertmanager | Grouping, deduplication, routing, inhibition, resolved notifications |
| Blackbox Exporter | External-style synthetic HTTP availability test |
| k6 OSS | Optional repeatable traffic generation |
| Docker Compose | Local orchestration |
| Pytest | Unit and configuration tests |
| GitHub Actions | CI validation using free public-repository runners |

No paid cloud account or proprietary monitoring service is required.

## SLI and SLO Definitions

| SLO | Indicator | Objective |
|---|---|---:|
| Availability | Successful synthetic probes to `/health/ready` | 99.9% over 30 days |
| Request success | SLO-eligible requests not returning 5xx | 99.5% over 30 days |
| Latency | SLO-eligible requests completed within 500 ms | 99% over 30 days |

See [`docs/slo.md`](docs/slo.md) for formulas, error budgets, burn rates, and PromQL.

## Golden Signals

- **Latency:** request histogram with P50, P95, and P99 recording rules.
- **Traffic:** per-second request rate for customer-facing endpoints.
- **Errors:** five-minute HTTP 5xx ratio.
- **Saturation:** active worker utilization and waiting queue depth.

The Grafana dashboard also shows synthetic availability, SLO compliance, remaining error budget, and burn rate.

## Services

| Service | URL | Purpose |
|---|---|---|
| Observed application | `http://localhost:8000` | Application under monitoring |
| Application metrics | `http://localhost:8000/metrics` | Prometheus exposition endpoint |
| Prometheus | `http://localhost:9090` | Metrics, rules, alerts, and PromQL |
| Grafana | `http://localhost:3000` | Reliability dashboard |
| Alertmanager | `http://localhost:9093` | Alert grouping and routing |
| Blackbox Exporter | `http://localhost:9115` | Synthetic probing |
| Local alert sink | `http://localhost:5001/alerts` | Inspect firing and resolved webhook events |

Grafana development credentials are `admin` / `admin`. Change these before exposing the stack outside a local machine.

## Prerequisites

- Docker Desktop or Docker Engine with Compose v2.
- Python 3.11 or later for local tests and incident automation.
- GNU Make is optional; every Make target maps to a normal command.

## Start the Stack

```bash
make up
# Equivalent: docker compose up --build -d
```

Confirm service health:

```bash
curl http://localhost:8000/health/ready
curl http://localhost:9090/-/ready
curl http://localhost:5001/health
```

Generate sustained traffic in another terminal:

```bash
make load
```

Open Grafana and select **Observed App — SLO and Golden Signals**.

## Run the Availability Incident Drill

```bash
make incident
```

The drill performs the following sequence:

1. Clears previous test alerts and confirms all dependencies are ready.
2. Sends background workload traffic.
3. Injects an `unavailable` failure through the protected lab endpoint.
4. Waits for `SyntheticAvailabilityDown` to reach Alertmanager and the local alert sink.
5. Records detection time.
6. Clears the failure.
7. Waits for `probe_success` to return to `1` and for the resolved notification.
8. Calculates MTTD, service recovery time, end-to-end MTTR, and alert-resolution lag.
9. Writes JSON evidence and a completed Markdown report to `incidents/generated/`.

A normal result will vary with the 10-second scrape/evaluation intervals, the 30-second alert hold period, and Alertmanager grouping delay. The script records actual timestamps rather than claiming a fixed result.

## Other Controlled Failure Modes

```bash
make failure-latency     # Adds one second of application latency
make failure-errors      # Returns 503 for eligible requests
make failure-saturation  # Holds the worker pool and creates queue pressure
make recover             # Clears any active failure
```

The failure endpoint requires `X-Failure-Key`. The default value is intentionally suitable only for this local lab. Override `FAILURE_INJECTION_KEY` through the environment for shared environments.

## Alert Severity Tiers

| Severity | Intended action | Examples |
|---|---|---|
| Critical | Immediate incident response or paging | Synthetic outage, rapid SLO burn |
| Warning | Prompt engineering triage | High errors, latency, saturation, slower SLO burn |
| Info | Dashboard/ticket signal | Slow probe, absent traffic |

Alertmanager groups alerts by service, alert name, and severity. A critical availability outage inhibits lower-severity symptom alerts for the same service. Critical and warning alerts also suppress equivalent lower-severity duplicates.

## Documentation

- [`docs/architecture.md`](docs/architecture.md): system and data-flow design.
- [`docs/slo.md`](docs/slo.md): SLI/SLO catalog, error budget, and burn-rate policy.
- [`docs/runbook.md`](docs/runbook.md): investigation, mitigation, escalation, and recovery checks.
- [`docs/post-incident-report-template.md`](docs/post-incident-report-template.md): reusable incident template.
- [`incidents/README.md`](incidents/README.md): generated evidence structure.

## Tests and Validation

Install local test dependencies:

```bash
python -m pip install pytest fastapi prometheus-client httpx pyyaml requests
```

Run tests:

```bash
make test
```

Validate Docker Compose, Prometheus rules, and Alertmanager configuration using the pinned container images:

```bash
make validate
```

The repository CI performs Compose validation, Python tests, JSON/YAML configuration tests, `promtool` checks, and `amtool` checks.

## Repository Layout

```text
.
├── alert-sink/                  # Local webhook receiver and alert event store
├── alertmanager/                # Routing, grouping, and inhibition configuration
├── app/                         # Instrumented FastAPI service and failure controller
├── blackbox/                    # Synthetic-probe configuration
├── docs/                        # Architecture, SLOs, runbook, report template
├── grafana/                     # Provisioned data source and dashboard as code
├── incidents/generated/         # Drill-generated JSON and Markdown evidence
├── load/                        # k6 traffic profile
├── prometheus/                  # Scrape, recording, SLO, and alert rules
├── scripts/                     # Automated incident drill and measurement
└── tests/                       # Application and observability configuration tests
```

## Interview Explanation

> I built a local SRE monitoring platform around an instrumented FastAPI service. I defined availability, success-rate, and latency SLOs; implemented RED and worker-saturation metrics; added independent synthetic probing; and created multi-window burn-rate alerts. Alertmanager routes critical, warning, and informational alerts, groups duplicates, and inhibits symptom alerts during a confirmed outage. I also built a controlled failure drill that measures MTTD and MTTR from actual alert and recovery timestamps and generates a post-incident report.
