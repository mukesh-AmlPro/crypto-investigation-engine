# Decision Log

| Date | Decision | Reason |
|---|---|---|
| 2026-12-03 | Crypto-only product; no academy, customer screening, JRA or STR studio | Owner decision; master plan §5 |
| 2026-12-03 | Keep FastAPI + single-page vanilla JS frontend (not React yet) | Replacing the frontend architecture needs owner approval (§19); strict CSP achieved without a build step |
| 2026-12-03 | SQLite, single instance | Master plan "SQLite initially"; PostgreSQL is a future migration |
| 2026-12-03 | Free hosting via Docker + Cloudflare Quick Tunnel | Owner asked for ₹0 hosting; named tunnel path documented |
| 2026-12-04 | Normalised adapters over free public sources, all replaceable by env vars | Independence without paid dependencies (§5.18); self-hosting path stays open |
| 2026-12-04 | Monero: validation + tx existence only | Amounts/parties are cryptographically hidden; anything more would be invented |
| 2026-12-04 | OFAC only for sanctions addresses | Only OFAC publishes structured crypto addresses; names never converted to addresses |
| 2026-12-04 | Sanctions dataset missing ⇒ risk "Insufficient data" | Master plan: unknown data must not become Low risk |
| 2026-12-04 | Cross-chain links require labelled bridge evidence | Master plan: never link by similar amounts |
| 2026-12-04 | Exactly two roles; old admins except the oldest active one become Investigators | Master prompt §4 (one Super Admin, enforced in the database). Oldest active admin is the most likely owner account; the change is audited and reversible only by the owner via data restore |
| 2026-12-04 | Investigators manage (incl. close) their own cases; only the Super Admin assigns | §4 "Create and manage authorized cases"; with no senior role, assignment is oversight |
| 2026-12-04 | Super Admin MFA recovery only on the server console | Only one Super Admin, so nobody else can reset it online; server access proves ownership |
| 2026-12-04 | No bundled label database | Labels must carry verifiable sources; none could be verified from the build environment |


## 2026-12-04 — Bundled official bridge labels

Decision: ship a small label pack of canonical bridge contracts, each copied verbatim from the operator's own documentation page, and load it at start-up. Reason: cross-chain correlation requires bridge evidence and a fresh installation had none, so the feature could never link anything. Only operator-published addresses are included (no third-party or community lists), so the "never invent labels" rule holds.
