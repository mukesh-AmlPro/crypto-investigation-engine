# Next Action

Single source of status: [`ROADMAP.md`](ROADMAP.md) (generated from `docs/roadmap/roadmap.json`).
Order and reasons: [`docs/roadmap/ANALYSIS.md`](docs/roadmap/ANALYSIS.md).

1. **Developer:** finish Customers (ROADMAP S8.4) on branch `feat/customers`: rename `POST /customers/{id}/screen`
   to an address-only name so `test_launch_scope_guard.py` passes, then merge. Expected: S8 rises, all CI green.
2. **Owner decisions (blocked items):** person OSINT (S10.3), STR/SAR (S8.5), branch protection on a private repo (S1.6),
   ClamAV (S1.8), lawyer review and operator details (S12.4, S12.5), free API keys (S2.4).
