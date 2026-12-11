# Internal security review — 2026-12-11

Roadmap S1.9 needs an **external** review. This internal pass prepares it: it records what was checked, what was
fixed, and where an outside reviewer should spend their time. It is not a substitute for that review.

## What was run

| Check | Tool | Result |
|---|---|---|
| Static analysis of `backend/app` (23,101 lines) | Bandit 1.9 (`-ll`) | 0 high; 47 medium, all reviewed below; 1 fixed |
| Known-vulnerable Python dependencies | pip-audit on `backend/requirements.txt` | No known vulnerabilities |
| Secrets in git history | full-history scan (earlier today, before the repository went public) | Only test fixtures |
| Production response headers (`/`, `/dashboard/`, `/api/v1/auth/me`) | browser fetch, owner signed in | CSP, HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy, COOP and Cache-Control are all present |
| Production cookies | browser | The session cookie is `HttpOnly` and `Secure`. Only the CSRF token can be read by scripts, which double-submit CSRF protection requires. |
| Dashboard pages | `scripts/ui_page_audit.py` (26 pages, desktop + phone) | No page or console errors |

## Findings

1. **Fixed: OFAC XML was parsed with the standard library `ElementTree`** (Bandit B314). The SDN file comes from a
   government site, but a tampered or proxied file could carry an entity-expansion ("billion laughs") or
   external-entity payload. Parsing now uses `defusedxml` (PSF-2.0), which refuses both. A bad file is recorded as a failed
   update and the previous dataset is kept. Tests: `backend/tests/test_sanctions_xml_safety.py`.
2. **Reviewed, no change: 46 "SQL built from strings" warnings** (Bandit B608). Every one was read. The interpolated
   parts are one of these:
   - `?` placeholder lists;
   - fixed table or column names from code;
   - column names taken from Pydantic model fields with `model_dump()`, so unknown keys never reach SQL;
   - a usage metric checked against an allowlist before use (`entitlements.reserve`).

   User values always travel as bound parameters. Reviewers should still spot-check `auth.py` (user update),
   `case_management.py` (case update) and `intel/monitoring.py` (alert filters).
3. **By design: one cookie can be read by scripts.** It is the CSRF token. The session cookie cannot be read by scripts.

## Where an external reviewer should focus

- Authentication and step-up: password, MFA and recovery codes, the session lifetime, and the "Confirm it's you"
  re-authentication on sensitive actions.
- Tenant isolation: the organisation lists, flagged-inflow case lookups, module switches and analytics all filter by
  `tenant_id`.
- Outbound requests: server-side requests to blockchain sources, OSINT (RDAP, DNS-over-HTTPS, crt.sh, Wayback) and
  alert webhooks. Check the redirect guard, the host allowlist (`docs/EGRESS_HOSTS.txt`) and SSRF protections.
- Evidence uploads: size and type limits. Malware scanning is not enabled (S1.8 is waiting on the owner).
- JARVIS on the owner's PC: the loopback-only listener, the token, approval binding and the opt-in Telegram channel
  (`jarvis/`).
- The public scam-report form: abuse, rate limits and review workflow.

## How to repeat this pass

```bash
pip install bandit pip-audit
bandit -q -r backend/app -ll
pip-audit -r backend/requirements.txt
```
