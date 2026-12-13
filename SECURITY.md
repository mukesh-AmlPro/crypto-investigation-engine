# Security

AMLPro is read-only investigation software: it never requests private keys or seed phrases, signs transactions or moves funds.

Implemented controls: password + TOTP MFA (mandatory for admins), RBAC, tenant and case isolation, step-up re-authentication, idle timeout, session management, CSRF tokens, strict CSP and security headers, rate limiting, hash-chained audit trail with signed checkpoints, encrypted evidence vault with SHA-256 verification and malware scanning, key rotation tooling, backup/restore, fail-closed production config, dependency audit in CI.

Details: `docs/ENTERPRISE_SECURITY_ARCHITECTURE.md`, `docs/SECURITY_OPERATIONS.md`, `docs/AUTHENTICATION_RBAC.md`.

## Reporting a vulnerability

Contact the repository owner privately through GitHub. If GitHub's private vulnerability reporting is enabled for this repository, use its Security tab to submit a report; otherwise use the owner's private GitHub contact channel. Do not open a public issue with exploitable details before coordinated disclosure. Include a concise impact description and reproducible steps; do not send production credentials, access tokens, private case evidence, or other sensitive user data. No bounty or response-time guarantee is offered.

No independent penetration test has been performed yet.
