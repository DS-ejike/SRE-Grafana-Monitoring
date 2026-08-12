# Observed App Alert Runbook

## First Response Checklist

1. Confirm the alert's `service`, `severity`, `category`, and start time.
2. Open Grafana and correlate synthetic availability with latency, errors, traffic, and saturation.
3. Check active alerts in Prometheus and Alertmanager before acting on a derivative symptom.
4. Verify the application readiness endpoint from outside the application container.
5. Mitigate customer impact first; preserve evidence for root-cause analysis afterward.

## SyntheticAvailabilityDown — Critical

**Meaning:** The Blackbox Exporter cannot obtain HTTP 200 from `/health/ready` for at least 30 seconds.

**Validate**

```bash
curl -i http://localhost:8000/health/ready
curl "http://localhost:9115/probe?module=http_2xx&target=http://app:8000/health/ready"
```

**Investigate**

- Check whether a controlled failure is active: `curl -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure`.
- Review `probe_success`, `probe_http_status_code`, and `up{job="observed-app"}`.
- Check container state with `docker compose ps` and app logs with `docker compose logs app`.

**Mitigate**

```bash
curl -X DELETE -H 'X-Failure-Key: local-lab-only' http://localhost:8000/admin/failure
# If the process itself is unhealthy:
docker compose restart app
```

**Escalate:** In production, page the service owner immediately if the outage persists or the error budget is burning rapidly.

## AvailabilitySLOBurnRateCritical — Critical

Confirm both burn-rate windows, then determine whether the source is sustained probe failure or intermittent outages. Prioritize restoring availability. Freeze risky deployments until the burn rate returns to an acceptable level.

## AvailabilitySLOBurnRateWarning — Warning

Review recent probe failures and deployment changes. Create an engineering action if consumption persists even when no single outage meets the critical threshold.

## HighRequestLatency — Warning

Compare P50, P95, and P99 latency. Check worker saturation and queue depth. Validate downstream latency and recent changes. Reduce load, roll back a regression, or increase safe capacity.

## HighErrorRate — Warning

Inspect status-code distribution and application logs. Determine whether errors are validation failures, dependency failures, or injected failures. Roll back or disable the failing path when impact is ongoing.

## WorkerPoolSaturation — Warning

Check `app_work_in_progress`, `app_work_capacity`, and queue depth. Confirm whether demand increased or work duration regressed. Reduce incoming traffic, remove the slow operation, or scale worker capacity after validating resource headroom.

## WorkQueueGrowing — Warning

A growing queue indicates demand is exceeding service capacity. Correlate with latency and saturation. Avoid scaling blindly if a downstream dependency or lock is the bottleneck.

## SyntheticProbeSlow — Info

Review probe phase timings and compare them with application latency. Treat as an early signal; escalate only if it trends upward or consumes latency budget.

## NoApplicationTraffic — Info

Confirm whether low traffic is expected. Check load generation, routing, and client activity before declaring an incident.

## Recovery Verification

Recovery is complete only when all of the following are true:

- The readiness endpoint returns HTTP 200.
- `probe_success{service="observed-app"}` is `1` for consecutive scrapes.
- The critical alert is resolved in Alertmanager.
- Error and latency metrics return toward baseline.
- A post-incident report records MTTD and MTTR.
