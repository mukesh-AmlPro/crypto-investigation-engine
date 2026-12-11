# Monitoring and alerts (master prompt §28)

Where: **Watchlist** page. Add an address as **Watch**, then use **Monitoring rules** on its row.

## Coverage and latency (shown in the dashboard)
- A background job checks monitored addresses every `AMLPRO_MONITOR_INTERVAL_MINUTES` (default **15**; `0` turns it off). Anyone can press **Check now**: Investigators check their own addresses; the Super Admin checks everyone's.
- Each check reads the **most recent history page** (about 50 transfers). More than that between two checks can be missed, and source outages delay checks. BNB Smart Chain and Ethereum can use PublicNode's free `newHeads` WebSocket subscriptions as triggers for history-based checks, at most once every five minutes per network. These are **not real-time wallet monitors**: a block event carries no address-specific transaction evidence, and normal address history supplies alerts. If a subscription is unavailable, periodic polling remains enabled as the completeness fallback. The status card shows each enabled network's connection/fallback state.
- The first check of an address records a **baseline**. Existing history raises no activity alerts.
- Event triggers currently support `bnb-smart-chain` and `ethereum`; other chains use polling. A trigger re-reads normal address history so alerts preserve the adapter's source and coverage evidence.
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


## WebSocket event-assisted checks
When enabled, AMLPro opens a free PublicNode BNB WebSocket subscription to `newHeads`. A new block is only a prompt to re-read the normal BNB address history source, at most once every five minutes. The event stream does not carry address-specific transactions or alert evidence. Subscription status is visible through the authenticated monitoring status endpoint; the endpoint continues to say `real_time: false`. Failed connections reconnect with backoff, and periodic history polling stays enabled as the completeness fallback. This is currently BNB-only and depends on the public endpoint's availability and limits.
