# AMLPro visual design references (S12.21)

`references/` holds the owner-supplied concept screenshots ("AMLPro Complete Visual Design References",
received 2026-12-19). They are the primary design inspiration for the S12.21 Enterprise UI/UX transformation.

Rules that come with them:

- They are inspiration, not specifications. Layout, density and visual quality should match or beat them.
- Every number, wallet, case ID, rights badge and label in the images is illustrative. Production screens show
  only live values from the AMLPro APIs; nothing is copied from the images.
- Existing functions, permissions, plan limits, source provenance and dataset restrictions stay unchanged.
  Research datasets (MBAL, BitcoinHeist) are never shown as "licensed" or as attribution; their badges follow
  `app/central_intel.py` `POLICY`.
- Where accessibility, hierarchy or usability needs it, improve on the reference (WCAG AA contrast, keyboard
  focus, 360 px layouts, empty/loading/error states).
- A workspace is marked visually complete only after a production Chrome screenshot has been compared with its
  reference page and recorded in `docs/roadmap/ui_visual_progress.json`.

| Page | Reference | Roadmap subtask | Key components to reproduce |
|---|---|---|---|
| 02 | `02-command-centre.jpg` | S12.21.09 / S12.21.10 | Global search bar, quick-action buttons, dataset KPI tiles, fund-flow preview, risk donut, recent investigations table, network coverage grid |
| 03 | `03-trace.jpg` | S12.21.01 | Case/trace header strip, Graph/Sankey/Timeline/Counterparties/Evidence tabs, parameter rail, graph canvas with zoom controls and legend, node detail drawer (source evidence, risk context, transactions), horizontal event timeline |
| 04 | `04-explorer.jpg` | S12.21.02 | Wallet profile strip with risk score and key flags, balance history area chart, token composition donut, first funding source, wallet timeline, counterparty radial map, hour-by-weekday heatmap, filterable paginated transactions table, research and evidence panel |
| 05 | `05-defi.jpg` | S12.21.03 | Protocols/Contract interactions/Tokens/Bridges/Multisig/Evidence tabs, target summary strip, protocol interaction graph, asset-flow Sankey, token portfolio donut, protocol exposure bars, multisig approval stepper, contract transactions table |
| 06 | `06-monitor.jpg` | S12.21.04 | Watchlists/Alerts/Activity/Risk changes/Rules/Delivery tabs, KPI tiles with deltas and data freshness, stacked alert timeline, severity donut, urgent review queue, monitored wallets table, alert escalation timeline |
| 07 | `07-risk.jpg` | S12.21.05 | Network + address screen bar, wallet profile strip, risk result badge, score bar, severity distribution, direct-match status, exposure-by-category stacked bar, counterparty relationship map, model factor waterfall, sub-tabbed transactions table with review actions |
| 08 | `08-cases.jpg` | S12.21.06 | My cases/Team cases/Evidence/Customers/Playbooks/Reports tabs, filter bar, kanban by status, case detail drawer (owner, due date, status, actions, evidence checklist, notes, case timeline, report preview) |
| 09 | `09-assistant.jpg` | S12.21.07 | Research/Explain risk/Draft report/Review tabs, recent investigations, task prompts, evidence-grounded answer panel, suggested next checks, human-approval bar, cited evidence with reliability, coverage and caveats |
| 10 | `10-osint.jpg` | S12.21.08 | Multi-victim/Domains/Infrastructure/Entity research/Evidence tabs, analysis scope rail, relationship graph (confirmed vs uncertain edges), selected-item drawer with source confidence, domain change timeline, analyst evidence table |
| 11 | `11-central-intelligence.jpg` | S12.21.09 / S12.21.10 | Eleven tabs, dataset KPI tiles, overlap note, network coverage bars, dataset inventory with rights badges, exact-match lookup, storage donut with backup status |
