# Monitoring and alerts (master prompt §28)

Where: **Watchlist** page. Add an address as **Watch**, then use **Monitoring rules** on its row.

## Coverage and latency (shown in the dashboard)
- A background job checks monitored addresses every `AMLPRO_MONITOR_INTERVAL_MINUTES` (default **15**; `0` turns it off). Anyone can press **Check now**: Investigators check their own addresses; the Super Admin checks everyone's.
- Each check reads the **most recent history page** (about 50 transfers). More than that between two checks can be missed, and source outages delay checks. BNB Smart Chain also uses PublicNode's free `newHeads` WebSocket subscription as a trigger for a history-based check, at most once every five minutes. This is still **not real-time monitoring**: the subscription does not carry transaction evidence, event support can be unavailable, and polling remains the completeness and reconnect fallback. The status card shows the active or fallback state.
- The first check of an address records a **baseline**. Existing history raises no activity alerts.
- BNB event triggers are limited to the `bnb-smart-chain` network; other chains use polling. A trigger re-reads normal address history so alerts preserve the adapter's source and coverage evidence.
- Retrieval errors are stored on the rule (`last_error`). They are not turned into alerts.

## Rules (per watched address)
| Rule | Default | Alert type and severity |
|---|---|---|
| Exact sanctions match: the address itself or a counterparty (official list, exact match only) | on | `sanctions_match`, critical |
| High-risk labelled counterparty (label category weight ≥ 60) | on | `high_risk_counterparty`, high |
| Large transfer at or above a threshold amount | off (no threshold) | `large_transaction`, medium |
| New counterparty | on | `new_counterparty`, low |
| Every new transfer | off | `activity`, low |

Filters: direction (in / out / both) and assets (symbols or token contracts). Each transaction raises each alert type at most once.

## Working alerts
- **Acknowledge**, **Resolve** and **Reopen** are available on every alert.
- **Assign**: Investigators can assign only to themselves. The Super Admin can assign to anyone, and the assignee then sees the alert.
- **Create case** opens a case with the address as subject, adds a note with the alert details, links the alert and marks it acknowledged.
- Investigators see their own alerts and alerts assigned to them; the Super Admin sees all alerts.
- Every action is in the audit trail.

## Notifications
In-app alerts are always on. Email is optional (minimum severity selectable) and is sent only when SMTP is configured on the server (`AMLPRO_SMTP_*`, the same settings as password recovery). The preferences card shows whether it is configured.


## BNB event-assisted checks
When enabled, AMLPro opens a free PublicNode BNB WebSocket subscription to `newHeads`. A new block is only a prompt to re-read the normal BNB address history source, at most once every five minutes. The event stream does not carry address-specific transactions or alert evidence. Subscription status is visible through the authenticated monitoring status endpoint; the endpoint continues to say `real_time: false`. Failed connections reconnect with backoff, and periodic history polling stays enabled as the completeness fallback. This is currently BNB-only and depends on the public endpoint's availability and limits.


## New-block accelerators (S6.5)
AMLPro opens one keyless PublicNode `newHeads` WebSocket for each of these networks: BNB Smart Chain, Ethereum, Polygon, Arbitrum One, Optimism and Avalanche C-Chain. A connection opens only while at least one address on that network is watched. A new block starts a history check of that network's watched addresses, at most every 5 minutes. Alert facts still come from the normal history sources, and polling stays in place as the safety net.
- Choose networks with `AMLPRO_MONITOR_SUBSCRIPTION_NETWORKS` (comma-separated; the default is all six). `AMLPRO_MONITOR_BSC_SUBSCRIPTIONS=false` still switches BNB off.
- Override a feed with `AMLPRO_SOURCE_<NETWORK>_WS_URL`, for example `AMLPRO_SOURCE_ETHEREUM_WS_URL`.
- `GET /api/v1/monitoring/status` reports each feed in `event_subscriptions`.

## Muting a noisy alert type

`PUT /api/v1/monitoring/alerts/{alert_id}/mute` with `days` (1 to 30) and a `reason` mutes that alert's type on that
watched wallet. `GET /api/v1/monitoring/mutes` lists active mutes and `DELETE /api/v1/monitoring/mutes/{watch_id}/{alert_type}`
ends one early.

- A mute ends by itself at `muted_until`. There is no permanent mute.
- A muted alert is still recorded, as resolved with the mute in its details. It sends no notification and is left out of the
  median time to resolve.
- High and critical alerts, coverage gaps and domain changes cannot be muted.
- Muted medium alerts still count towards `correlated_alerts`, which is high and always notifies.
- Only the owner of the watched wallet or a Super Admin can mute. Both muting and removing a mute are in the audit log.

## Deadlines and escalation

An open critical alert is due within 4 hours and a high alert within 24 (`AMLPRO_ALERT_DUE_CRITICAL_HOURS`, `AMLPRO_ALERT_DUE_HIGH_HOURS`).

- `GET /api/v1/monitoring/alerts` returns `escalation` for each alert and accepts `overdue=true`; `overdue_count` gives the total.
- After each monitoring cycle, an overdue alert is escalated once. The owner, the assignee and the organisation's Super Admins get one e-mail per run listing their alerts, only if they turned alert e-mail on at that severity. Alerts older than 14 days are marked overdue without an e-mail.
- `POST /api/v1/monitoring/alerts/{alert_id}/escalate` with a `reason` escalates an alert by hand.
- Acknowledging an alert stops its deadline. Escalation does not change status, severity or any score.
