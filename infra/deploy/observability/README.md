# Observability assets

Pre-built observability configuration for SchemaDrift deployments. These files are
deployment-time configuration, not application code; nothing here runs in CI and no
metric is emitted until the deployment wires an OpenTelemetry collector/Prometheus
scrape for the apps.

## Contents

- `prometheus-rules.yml` — alerting rules (`schemadrift-slo`, `schemadrift-security`,
  `schemadrift-operations`).
- `grafana-dashboard.json` — "SchemaDrift — Overview" dashboard (import via
  Grafana → Dashboards → Import).

## Metric contract

The assets reference these metric names; the deployment's collector must expose them:

| Metric | Type | Meaning |
|---|---|---|
| `schemadrift_http_requests_total` | counter, labelled `status`, `route` | HTTP requests |
| `schemadrift_http_request_duration_seconds_bucket` | histogram, labelled `route` | request latency |
| `schemadrift_tenant_isolation_violations_total` | counter | RLS/authz denial anomalies |
| `schemadrift_audit_hash_chain_gap_total` | counter | missing audit hash-chain links |
| `schemadrift_approval_bypass_attempts_total` | counter | Tier-2/3 approval bypass attempts |
| `schemadrift_production_write_rejected_total` | counter | production write attempts rejected |
| `schemadrift_approval_decisions_total` | counter, labelled `outcome` | approval outcomes |
| `schemadrift_model_cost_usd_total` | counter | accumulated model spend (USD) |
| `schemadrift_retention_purge_failures_total` | counter | retention purge job failures |
| `schemadrift_sandbox_reaped_total` | counter | sandboxes reaped by the reaper |

## Wiring

1. Run an OpenTelemetry Collector alongside the API/MCP services; scrape it with
   Prometheus. Map OTel metric names to the names above in the collector's
   `transform`/`metricstransform` processor, or record metrics under these names
   directly via the app's metrics exporter once instrumented.
2. Load `prometheus-rules.yml` into Prometheus (`rule_files`) and reload.
3. Import `grafana-dashboard.json` and select the Prometheus datasource.
4. Route `severity=critical` alerts to the security on-call; `page` to the service
   on-call; `warning` to a ticket queue. Alertmanager routing is intentionally left
   to the operator (environment-specific endpoints and secrets).

These assets contain no credentials. Do not add any.
