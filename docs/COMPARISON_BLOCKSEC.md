# AMLPro vs BlockSec Phalcon: what to adopt

Reviewed 2026-12-11 from BlockSec's public pages and the signed-out views of
app.blocksec.com (Compliance). Phalcon Security and Phalcon Network apps need a
customer login, so only their product pages were reviewed.

## How BlockSec is organised

BlockSec sells separate apps, each with its own login and dashboard:
Compliance, Security, Network, Explorer, MetaSleuth and Trace.ai, joined by a
product switcher in the top bar. AMLPro keeps the opposite model on purpose:
one workspace, one login, eight modules. We keep that, and borrow the parts
of their product and layout that help users.

## Phalcon Compliance (closest to AMLPro)

| Area | Phalcon Compliance | AMLPro today | Action |
|---|---|---|---|
| Home | Large centred search, Batch screen, "Compliance hotspots" chips (sanctioned / attack / trafficking entities), insights feed | Search, example chips, panels, platform health | Add a hotspots row built from the OFAC change feed and reviewed incidents |
| Addresses / Transactions | One table of every screened item: risk summary badges, tags, filters (chain, risk, tag), bulk actions, re-screen, KYA/KYT/STR report | History page, per-item reports | Add a "Screened items" register with filters, tags and bulk re-screen |
| Monitor | Watchlist with quota, risk-change timeline per address, notification target shown on top | Watchlist, rules, email alerts | Add a per-address risk timeline |
| Alert Hub | Assign to a teammate, comments, mark resolved, audit trail | Open / acknowledged / resolved, alert to case | Add assignee and comments |
| Customers | Group addresses and transactions into one customer entity with combined inflow/outflow and risk | Not available | Add a customer-entity profile (phase 2) |
| Analytics | Risk trend, risk-level distribution, usage by chain, written AI summary | Not available | Add an analytics page from our own screening history |
| Risk engine | Custom rules: risk categories, deposit/withdrawal, direct/indirect, USD threshold, severity; FATF templates | Fixed, explainable indicators | Add configurable rules with sensible templates (phase 2) |
| Notification channels | Email, Webhook, Telegram, Lark, Slack, Discord, PagerDuty | Email only | Add Webhook, Telegram, Slack, Discord |
| Blacklist / whitelist | Organisation lists, blacklist-interaction screening | Not available | Add organisation lists used by screening |
| Reports | KYA, KYT, STR/SAR export | Case PDF/JSON with hash | STR/SAR held: the earlier master plan §5 excludes it; owner decision (ROADMAP S8.5) |
| Signed-out preview | Every menu item opens a preview page with a picture and "Sign up for free" | Login page only | Add preview pages to products pages (already partly in /products) |
| Pricing | Free 3 checks/month; Essential $39 (25); Scale $699 (750, API, webhooks); Enterprise; pay-as-you-go $1.50/check | Free 10 wallet / 20 tx | Keep ours; consider credit packs later |

## Other BlockSec tools

- **USDT Freeze Checker:** shows whether an Ethereum or Tron address is on
  Tether's USDT blacklist, plus live freeze events and yearly stats. AMLPro
  can read the same on-chain status from the USDT contracts. **Add first:**
  small, high value for every wallet review.
- **Phalcon Explorer:** invocation flow, balance changes, fund flow inside one
  transaction, state changes, gas profiler, simulator, debugger, and a list of
  famous incident transactions. AMLPro already has call trace, balance changes
  and simulation. Add "famous incidents" example transactions and state
  changes; a source-level debugger is out of scope.
- **Trace.ai:** you describe an incident; it traces the funds and produces a
  report: incident overview, fund flow, "where the money landed" summary by
  entity type and entity (% of stolen, retained amount), per-entity deposit
  table, recommended next steps. AMLPro has the tracing and case report; add the
  "where it landed" summary and the recommended-actions section to the case
  report.
- **Phalcon Network:** shared intelligence; alerts a platform when flagged funds
  reach its monitored addresses. AMLPro equivalent: alert when a watched
  address receives funds from a sanctioned or flagged address (inflow alert).
- **Phalcon Security:** mempool attack detection and automatic blocking for
  DeFi protocols. Out of scope for an investigation product.

## Layout and UI ideas

1. Global search in the top bar on every page, not only on the overview.
2. Sidebar grouped as Screen / Monitor / Investigate / Configure / Account,
   with a collapse button.
3. Risk summary as small coloured badges (Sanctioned, Blacklisted, Large
   transfer, +N) in every table row.
4. Table toolbars: filter chips, "Clear all filters", column picker, bulk
   actions.
5. Signed-out preview pages for each module to improve sign-ups.

## Order of work and status

1. USDT/USDC issuer freeze status on wallet review — **done (#286)**.
2. Webhook, Telegram, Slack and Discord alert channels — **done (#287)**.
3. Alert assignee, comments and filters — **done (#288)**.
4. Compliance hotspots on the overview — **done (#289)**.
5. Analytics page — **done (#290)**.
6. "Where the funds went" summary on forward traces — **done (#291)**; adding it to the case PDF is next.
7. Organisation blacklist / whitelist with blacklist-interaction screening — **done (#292)**.
8. Configurable risk rules and customer entities — phase 2, not started.

Already present before this review: a search box in the top bar of every page (press `/`), and public
per-module product pages (`/products`).
