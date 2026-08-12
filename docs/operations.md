# Operations Guide

## Lifecycle Commands

```bash
make up        # Build and start the stack in the background
make down      # Stop containers and preserve named volumes
make clean     # Stop containers and remove local monitoring data
make restart   # Restart running services
```

## Health Validation

```bash
curl -fsS http://localhost:8000/health/ready
curl -fsS http://localhost:9090/-/ready
curl -fsS http://localhost:9093/-/ready
curl -fsS http://localhost:5001/health
```

Prometheus targets should be `UP` at `http://localhost:9090/targets`. The synthetic target appears under `blackbox-http` and uses the application readiness URL as its instance label.

## Configuration Validation

```bash
make config
make validate
make test
```

`make validate` uses the same pinned Prometheus and Alertmanager versions as the runtime stack, avoiding differences between local validation and execution.

## Generate Baseline Traffic

```bash
make load
```

The k6 profile sends five `/work` requests per second for 30 minutes. Stop it early with `Ctrl+C`.

## Incident Drill

```bash
make incident
```

Review generated evidence:

```bash
ls -lt incidents/generated/
cat incidents/generated/INC-*.md
```

## Inspect Alert Lifecycle

```bash
curl -s http://localhost:5001/alerts | python -m json.tool
```

The local sink captures Alertmanager firing and resolved payloads, including the receiver severity and receipt timestamp.

## Useful PromQL

```promql
probe_success{job="blackbox-http",service="observed-app"}
service:http_requests:rate5m{service="observed-app"}
service:http_errors:ratio_rate5m{service="observed-app"}
service:http_request_duration_seconds:p95_rate5m{service="observed-app"}
service:worker_saturation:ratio{service="observed-app"}
service:slo_availability:error_budget_remaining30d{service="observed-app"}
ALERTS{service="observed-app",alertstate="firing"}
```

## Troubleshooting

### No SLO data immediately after startup

Rate, increase, and rolling-window rules need multiple samples. Generate traffic and allow at least two scrape intervals. Thirty-day rules still calculate over the data currently available.

### Synthetic target is down while the app target is up

The metrics endpoint and readiness endpoint test different paths. Inspect the failure controller, readiness response, Blackbox Exporter logs, and probe output.

### Alerts fire in Prometheus but do not appear in the sink

Check Alertmanager status, routing labels, and logs:

```bash
docker compose logs alertmanager alert-sink
```

### Saturation alert does not fire

The saturation failure extends work duration but requires concurrent traffic. Start `make load` while the saturation mode is active.

### Reset all state

```bash
make recover
make clean
make up
```
