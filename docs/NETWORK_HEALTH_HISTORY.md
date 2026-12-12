# Network health history (S2.8 partial)

AMLPro keeps the latest network health result and a bounded history of up to 100 recent check events per network. Each event contains its check timestamp, reported network status, latest block when available, latency, coarse capability states, and a non-sensitive error code. The last successful LIVE check timestamp is stored independently of the rolling history so later failures and history pruning do not erase it.

The authenticated endpoint is:

`GET /api/v1/chains/health/history?network={network}&limit={1..50}`

Omit `network` to return summaries for networks with recorded history. Results are grouped by network and include `last_success_at` and a newest-first event list. Network identifiers are used as source targets; this history does not attribute a result to an individual upstream provider when an adapter uses fallback providers.

Provider exception strings, URLs, query values, and credentials are not included in the history payload or in the persisted health summary. Check details are reduced to coarse states such as `ok`, `partial`, `failed`, `needs key`, or `rate_limited`.

These observations describe bounded health checks, not complete chain history, provider-wide uptime, or the freshness of every data product. Provider-specific latency, per-source failover history, and background job execution history remain outside this increment.
