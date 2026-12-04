# Public website (master prompt §6)

`/` serves the public website (`frontend/home.html` and `home.js`). Navigation is exactly: **Home, Investigate, Features, Networks, Resources, Docs, Report Scam, Login**. There are no API, pricing, subscription or "buy" pages, links or calls to action. The technical info that `/` used to return as JSON is now at `/api/v1/info`, without an API-docs link.

| Section | Content |
|---|---|
| Home | Identity, introduction, investigator login, report-a-scam button, and a sample investigation clearly marked *illustration · made-up data* |
| Investigate | Search box. Searching requires sign-in; the search continues automatically in the dashboard after login. No public registration |
| Features | Only features that exist in the app |
| Networks | All 23 networks from `GET /api/v1/public/networks`: implementation status and the **last real check** result ("NOT CHECKED" until one has run), plus key or design limitations |
| Resources | Playbook topics, scam-awareness tips, official sources (OFAC search, India cybercrime portal, FBI IC3), how to read results |
| Docs | Getting started, known limitations, security, supported functionality |
| Report Scam | Public form: network, validated address, transaction hash, type, description, evidence links, amount, optional contact |
| Login | `/dashboard/` (secure login, MFA) |

## Public scam reports
- `POST /api/v1/public/scam-reports` (public). The address is validated for the chosen network.
- Abuse controls:
  - A hidden honeypot field: bot submissions are not stored.
  - At most 5 reports per hour per connection. The IP is stored only as a salted hash.
- Reports are stored as **UNVERIFIED**. They are never published and never used for risk, screening or monitoring.
- The Super Admin reviews them under **Address labels → Public scam reports**: *Accept*, optionally creating an intelligence record with a chosen classification (default UNVERIFIED), or *Reject*. Everything is audited.

## Cinematic home page (December 2026)

Built to the owner's "Global Blockchain Intelligence Platform" creative brief. MetaSleuth was used only as a quality reference; layout, text and visuals are AMLPro's own.

| Part | What it shows | Data |
|---|---|---|
| Navigation | Platform · Blockchain Intelligence · Risk & Sanctions · Solutions · Networks · Resources, plus Sign In / Get Started (both open the investigator login, because there is no public registration). Mobile menu button. | — |
| Hero | Headline "See Beyond Transactions. Uncover the Hidden Flow.", two calls to action, live-backed counters, and a rotating 3D dotted globe with network nodes, transfer and cross-chain arcs, particles and mouse parallax | Counters come from `/api/v1/public/networks`. The globe is labelled "Illustrative visualisation · not live data". |
| Investigate | Address or transaction search (asks the visitor to sign in) | — |
| Ecosystem (A/B/C) | Investigation Engine, Sanctions & Risk, AML Compliance. Only features that exist in the app, each with where to find it. | — |
| How a trace reads | Animated victim → suspicious → intermediate → bridge → exchange flow | Marked "Illustrative demo data" |
| Solutions | Four use cases | — |
| Networks | Counters plus one card per network (status, capabilities, last check, limitation), with filters | Real registry and last real check. Setting names are never shown publicly. |
| Resources · Docs · Report Scam | As before | — |

Not included:
- **Academy**: it does not exist yet, so there is no link to it.
- Testimonials, partner logos and invented statistics.

**Globe engineering** (`frontend/globe.js`, `frontend/globe-data.js`):
- Drawn on a 2D canvas, with no Three.js or WebGL library. The page's security policy allows only scripts from AMLPro itself, and this saves about 600 KB.
- The land dots are sampled from Natural Earth 110 m (public domain).
- Runs as a single animation loop, which pauses when the globe is off-screen or the tab is hidden.
- Pixel ratio is capped, and small screens get fewer points.
- With `prefers-reduced-motion`, the globe is drawn once as a still image, and reveals and counters do not animate.
- The whole page, scripts and data together, is about 90 KB.
