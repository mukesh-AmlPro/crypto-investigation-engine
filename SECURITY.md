# Security

AMLPro is read-only investigation software: it never requests private keys or seed phrases, signs transactions or moves funds.

Implemented controls: password + TOTP MFA (mandatory for admins), RBAC, tenant and case isolation, step-up re-authentication, idle timeout, session management, CSRF tokens, strict CSP and security headers, rate limiting, hash-chained audit trail with signed checkpoints, encrypted evidence vault with SHA-256 verification and malware scanning, key rotation tooling, backup/restore, fail-closed production config, dependency audit in CI.

Details: `docs/ENTERPRISE_SECURITY_ARCHITECTURE.md`, `docs/SECURITY_OPERATIONS.md`, `docs/AUTHENTICATION_RBAC.md`.

Reporting a vulnerability: contact the repository owner privately (do not open a public issue). No independent penetration test has been performed yet.
