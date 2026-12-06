# AMLPro Security Test Matrix

Maps each security control to the automated tests that exercise it. Verified 2026-12-06 against
`main` (`4a68912`) plus this branch. Run: `cd backend && python -m pytest tests -q`
(security subset: the `security-tests` job in `.github/workflows/security.yml`).

This is an engineering test inventory. It is **not** a security certification, penetration test or
compliance attestation; an independent external review is still outstanding (PROJECT_STATUS acceptance item 18).

Status: **TESTED** (automated test asserts the behaviour) · **PARTIAL** (some paths tested, gap named) ·
**GAP** (no automated test) · **OPS** (needs deployment/owner configuration, not testable in CI).

| Control | Status | Tests / evidence | Gap or note |
|---|---|---|---|
| Authentication required on every API operation | TESTED | `test_security_perimeter.py::test_every_api_operation_requires_authentication_unless_explicitly_public` — enumerates all 165 OpenAPI operations; 154 return 401 anonymously; the 11 public ones are a pinned allowlist | New public endpoints must be added to the allowlist deliberately |
| Password hashing | TESTED | `test_auth.py` (login, bootstrap strength), `hash_password` used by every fixture | Algorithm review is part of the external review |
| Password change | TESTED | `test_auth.py::test_password_change_revokes_existing_sessions` | |
| Password recovery | TESTED | `test_auth.py::test_password_recovery_is_generic_single_use_and_revokes_sessions` | OPS: needs SMTP + public reset URL in production |
| Login attempt protection | TESTED | `test_auth.py::test_login_attempts_are_throttled_persistently`, `test_mfa.py::test_mfa_brute_force_is_throttled` | |
| MFA (TOTP + recovery codes) | TESTED | `test_mfa.py` (RFC 6238 vector, replay, single-use recovery, encrypted secret, mandatory Super Admin MFA, offline recovery) | |
| Session management | TESTED | `test_sessions_stepup.py` (idle expiry, listing, revocation, admin revoke), `test_hardening.py::test_deactivation_revokes_sessions` | |
| Step-up for sensitive actions | TESTED | `test_sessions_stepup.py::test_sensitive_admin_action_requires_recent_step_up_with_password`, `...requires_mfa_code_when_enrolled` | |
| RBAC (exactly one Super Admin + Investigators) | TESTED | `test_auth.py` (single Super Admin DB constraint, role immutability, investigator cannot create users), `test_role_migration.py`, `test_audit.py::test_audit_api_is_admin_only` | Exhaustive: `test_rbac_matrix.py` calls every operation as an Investigator; the 403 set must equal a pinned list of 24 Super-Admin-only operations |
| Case-level permissions / analyst ownership | TESTED | `test_case_management.py::test_analyst_case_ownership_and_tenant_isolation`, `test_evidence_vault.py::test_other_analyst_cannot_access_evidence` | |
| Tenant isolation | TESTED | `test_case_management.py`, `test_audit.py::test_cross_tenant_case_access_denial_is_audited`, tenant cases in `test_history_export.py`, `test_screening.py`, `test_scam_network.py`, `test_control_centre.py` | |
| Monitoring/Safe watch ownership | TESTED | `test_monitoring.py` (other investigator cannot see alerts), `test_safe_monitor.py::test_investigators_cannot_see_or_check_each_others_safe_watches` (PR #148) | |
| Audit logging (tamper-evident) | TESTED | `test_audit.py` (hash chain, update/delete rejected, modification and deletion detected, signed checkpoints, forged checkpoint detected, secret redaction) | |
| Evidence storage encryption + integrity | TESTED | `test_evidence_vault.py` (encrypted + hashed, tampered ciphertext, substituted file, missing file) | |
| Evidence retention + legal hold | TESTED | `test_evidence_vault.py::test_retention_and_legal_hold_block_deletion`, `::test_closed_case_rejects_new_evidence` | |
| Upload malware scanning | TESTED (code) / OPS | `test_malware_rekey.py` (infected rejected, fail-closed when scanner required) | OPS: no reachable ClamAV daemon provisioned in production yet; uploads are rejected fail-closed |
| Key rotation | TESTED | `test_malware_rekey.py::test_rekey_rotates_evidence_and_mfa_secrets` | |
| Secure shared links | TESTED | `test_sharing.py` (password + lockout, expiry, revoke, identical errors, watermark, audit) | |
| Input validation | TESTED | address validators (`test_chains.py`, `test_address_detection.py`), cursor validation (PR #146), Pydantic `extra="forbid"` models, decode-size limits (`test_safe_monitor.py`) | |
| Rate limiting | TESTED | `test_hardening.py::test_rate_limit_middleware` | In-process limiter ⇒ single instance only (KNOWN_ISSUES 9) |
| CSRF | TESTED | `test_hardening.py::test_csrf_required_for_cookie_sessions`, `::test_bearer_clients_are_not_subject_to_csrf` | |
| Security headers / CSP | TESTED | `test_hardening.py::test_security_headers_and_request_id`; frontend uses no inline scripts | |
| CORS | TESTED | No CORS middleware (same-origin dashboard); `test_security_perimeter.py::test_cross_origin_requests_are_not_granted_cors_access` asserts no `Access-Control-Allow-*` for a foreign origin (simple + preflight) and `Cross-Origin-Resource-Policy: same-origin` | Adding a CORS allowlist later must update this test |
| SQL injection | PARTIAL (review) | All values bound with `?`. 18 f-string SQL statements reviewed 2026-12-06: interpolated parts are constant clauses, `?` placeholder lists, or column names from Pydantic model fields / code-built dicts — never raw request keys | No fuzz test |
| XSS | TESTED | CSP header test.<br>Stored-XSS browser check: `backend/scripts/browser_xss_check.js`, workflow `AMLPro Browser Security Check`. HTML payloads are stored through the real API in case title, description and notes, a saved investigation, a watchlist note, label fields and the display name, and every rendering page is then inspected in Chromium for injected elements, inline handlers and `javascript:` links.<br>`test_label_url_safety.py` | **Finding fixed 2026-12-06:** label `source_url` accepted `javascript:` and was rendered as a hyperlink on the Address labels and Account security pages. CSP blocked execution. Non-http(s) URLs are now rejected on write and neutralised on read. A negative control on the unfixed code reports the finding. Reflected/DOM XSS in single-page views is covered by escaping review only |
| Error-message sanitisation | TESTED | `test_control_centre.py::test_unhandled_errors_are_recorded_by_middleware` — an unhandled exception returns 500 without the exception text or a traceback, and the stored error event omits the detail; providers raise typed `ChainError`s | |
| Production config fails closed | TESTED | `test_hardening.py::test_production_config_requires_keys_and_storage`, CI step "Verify production configuration fails closed" | |
| Backup integrity | TESTED (code) / OPS | `test_backup.py` (round trip, tamper rejected, no keys in backup) | OPS: production backup/restore never exercised |
| Dependency vulnerabilities | TESTED (CI) | `security.yml` → `pip-audit -r requirements.txt` | Python only; frontend has no npm dependencies |
| Secret scanning | TESTED (CI) | `backend/scripts/secret_scan.py`, step "Scan tracked files for committed secrets" in `security.yml` (this branch) | High-signal patterns only; not a full history scan |
| Branch protection | OPS | issue #117 | Repository admin setting |

## Next security work (in order)
1. ~~Browser XSS check~~ done (see the XSS row).
2. ~~Exhaustive admin RBAC check~~ done: `test_rbac_matrix.py` pins the Super-Admin-only operations.
3. OPS (owner): provision a ClamAV daemon for evidence uploads, run one production backup/restore drill, and enable branch protection (#117).
4. Multi-instance deployment needs a shared rate-limit store (the in-process limiter covers a single instance only).
5. Independent external penetration test before handling real case data.
