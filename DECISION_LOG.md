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
| 2026-12-04 | No bundled label database | Labels must carry verifiable sources; none could be verified from the build environment |
