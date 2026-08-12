# Service-Level Indicators and Objectives

## Scope

The service is the local `observed-app`. Requests to `/` and `/work` are SLO-eligible. Administrative, metrics, liveness, and readiness endpoints are excluded from request-based SLO calculations so operational traffic does not distort customer-facing reliability.

## SLI and SLO Catalog

| Reliability dimension | Service-level indicator (SLI) | Service-level objective (SLO) | Error budget |
|---|---|---|---|
| Availability | Proportion of successful Blackbox Exporter probes to `/health/ready` | **99.9% over a rolling 30-day window** | 0.1%, approximately 43m 49s in 30 days |
| Request success | Proportion of SLO-eligible requests that do not return HTTP 5xx | **99.5% over a rolling 30-day window** | 0.5% of eligible requests |
| Latency | Proportion of SLO-eligible requests completed in 500 ms or less | **99% over a rolling 30-day window** | 1% of eligible requests may exceed 500 ms |

The availability objective is the paging SLO because it represents the external user experience. Request success and latency provide complementary application-quality objectives.

## Golden Signals and Saturation

| Signal | Prometheus series or recording rule | Interpretation |
|---|---|---|
| Latency | `service:http_request_duration_seconds:p95_rate5m` | P95 duration of SLO-eligible requests |
| Traffic | `service:http_requests:rate5m` | Request arrival rate in requests per second |
| Errors | `service:http_errors:ratio_rate5m` | Fraction of eligible requests returning 5xx |
| Saturation | `service:worker_saturation:ratio` | Active worker usage divided by configured worker capacity |
| Queue pressure | `service:worker_queue_depth:max5m` | Maximum waiting requests observed over five minutes |
| Synthetic availability | `service:synthetic_availability:ratio5m` | Success ratio of external-style readiness probes |

## Burn-Rate Alerting

A burn rate compares current bad-event consumption with the rate permitted by the SLO. A burn rate of `1` consumes the budget exactly as fast as allowed; a burn rate greater than `1` consumes it too quickly.

The project uses multi-window availability alerts:

- Critical: both the 5-minute and 1-hour windows exceed `14.4x`.
- Warning: both the 1-hour and 6-hour windows exceed `6x`.

Using a short and long window together reduces false positives while still detecting fast budget consumption.

## PromQL Examples

```promql
# Current 30-day availability compliance
service:slo_availability:compliance30d{service="observed-app"}

# Remaining availability error budget; values below zero indicate exhaustion
service:slo_availability:error_budget_remaining30d{service="observed-app"}

# P95 application latency
service:http_request_duration_seconds:p95_rate5m{service="observed-app"}

# Current worker-pool saturation
service:worker_saturation:ratio{service="observed-app"}
```

## Operational Policy

- Critical alerts require immediate investigation during supported hours and paging in a real production environment.
- Warning alerts require prompt triage before they become customer-impacting.
- Informational alerts are ticket or dashboard signals and do not page.
- Reliability changes should be evaluated against SLO impact rather than individual metric thresholds alone.
