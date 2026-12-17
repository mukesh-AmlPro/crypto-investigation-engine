# Network source health centre (S2.8 partial)

The authenticated Data transparency centre includes the most recently recorded network health check: runtime status, latest observed block, check timestamp and coarse capability-check outcomes. It reads the existing `GET /api/v1/chains/health` snapshot and does not trigger a provider request.

The page suppresses raw provider exception details and capability error text. Missing or malformed fields remain explicitly unavailable. A single latest snapshot cannot establish historical failures, last-successful-sync across failures, provider lag, or background-job history. Those require durable history and source-specific telemetry, which remain outstanding for S2.8. The view does not imply that a network has full history or complete support.
