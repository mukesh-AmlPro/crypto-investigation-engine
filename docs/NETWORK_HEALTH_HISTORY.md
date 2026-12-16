# Network health history (S2.8 partial)

AMLPro keeps the latest network health result and a bounded history of up to 100 recent check events per network. Each event contains its check timestamp, reported network status, latest block when available, latency, coarse capability states, and a non-sensitive error code. The last successful LIVE check timestamp is stored independently of the rolling history so later failures and history pruning do not erase it.

The authenticated endpoint is:

`GET /api/v1/chains/health/history?network={network}&limit={1..50}`

Omit `network` to return summaries for networks with recorded history. Results are grouped by network and include `last_success_at`, a newest-first network event list, and `sources` grouped by capability with per-source current state and bounded events. Source observations include capability, safe source ID/name only when a successful response identifies a declared source and its HTTPS origin matches. Ambiguous/fallback/configured sources are represented as `source_id: unknown`; they are never inferred from adapter defaults or mutable fallback state.

Provider exception strings, URLs, query values, and credentials are not included in the history payload or in the persisted health summary. Check details are reduced to coarse states such as `ok`, `partial`, `failed`, `needs key`, or `rate_limited`.

## Observation age and job telemetry (S2.8 partial)

The snapshot and history payloads include `check_age_seconds` and `last_success_age_seconds`; each source observation includes the same age fields. These measure time since AMLPro recorded a health check. They are observation freshness indicators, not blockchain block lag or proof that a provider's tip is current.

The authenticated history response also includes a global `jobs` array, bounded to the requested limit (maximum 50), backed by at most 100 stored runs. Fixed job kinds distinguish scheduled full checks, scheduled offline rechecks, and administrator-triggered checks. Each row contains start/finish time, duration, number of networks, counts by coarse network result, and a coarse error code. It stores no network-specific errors, names, endpoint data, or exception text. Job completion means the bounded check cycle returned; per-network result counts still show degraded or unavailable networks.

These observations describe bounded health checks, not complete chain history, provider-wide uptime, or the freshness of every data product. Per-source latency is the measured duration of the bounded balance/history capability check, not an upstream request-only timing. Fallback attempts are not individually attributed. Background telemetry does not prove every scheduled cycle executed in production; deployment-level scheduler verification remains open.
