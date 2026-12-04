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
