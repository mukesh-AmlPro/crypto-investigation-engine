# Passkey backend contract (S1.13)

This backend increment provides authenticated passkey enrollment, owner-only listing and revocation, and WebAuthn assertion step-up for an existing full AMLPro session. It does not implement passwordless login or the investigator UI. S1.13 remains in progress.

## Deployment configuration

Set both values explicitly; missing or invalid configuration disables the routes with HTTP 503.

- `AMLPRO_WEBAUTHN_RP_ID`: relying-party DNS name.
- `AMLPRO_WEBAUTHN_ORIGINS`: JSON array of exact origins, for example `["https://investigate.example.org"]`.

The origin host must equal the RP ID or be its subdomain. Production origins must use HTTPS. Development HTTP is limited to localhost. The server does not infer trust from request headers. Configure values only after the canonical investigator origin and DNS ownership are confirmed.

## Routes

All routes are below `/api/v1/auth/passkeys`, use the authenticated session, and are protected by the existing CSRF middleware for state-changing requests.

- `GET /`: list safe metadata for the current user's passkeys. Credential IDs and public keys are never returned.
- `POST /registration/options` body `{"name":"Work key"}`: requires recent authentication; returns `challenge_id` and browser WebAuthn `options`.
- `POST /registration/verify` body `{"challenge_id":"…","name":"Work key","credential":{…}}`: requires recent authentication and verified user presence/verification.
- `DELETE /{passkey_id}`: requires recent authentication; only the owner's credential can be removed.
- `POST /assertion/options`: returns a short-lived challenge bound to the current user and session.
- `POST /assertion/verify` body `{"challenge_id":"…","credential":{…}}`: verifies user verification and updates only the current active session's `stepped_up_at`.

Registration/assertion challenges expire after five minutes, are bound to one session and purpose, and are consumed before verification so failed attempts cannot replay them. At most ten credentials are allowed per user. Verification errors are generic; raw credential payloads and verifier exceptions are not persisted in audit details.

## Acceptance limits

The current slice does not provide passwordless sign-in, recovery UX, cross-device management UI, production RP/origin configuration, browser interoperability evidence, or a deployed real-authenticator acceptance run. Tests that replace cryptographic verification with deterministic test doubles exercise endpoint lifecycle and replay controls; they do not establish authenticator interoperability or cryptographic verification correctness. Those require focused CI, browser testing, and production-origin owner configuration before S1.13 acceptance.
