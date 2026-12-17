# Scoped API tokens (initial backend slice)

S1.13 remains **IN PROGRESS**. Existing browser sessions and their revocation mechanisms remain separate and unchanged by this API-token slice.

## Supported contract

- A signed-in user may create and revoke their own tokens after recent re-authentication. A token has a required printable name, an explicit scope list and an expiry of 1–90 days (30 days by default); at most 10 unexpired, unrevoked tokens are active per user.
- The token secret is returned once as `amlpro_at_...`. Only its SHA-256 digest is stored. List responses expose token metadata and scopes, never the secret or digest.
- Scoped tokens are accepted only via an `Authorization: Bearer ...` header on the dedicated API routes. Browser cookies and ordinary session bearer values do not authenticate those routes.
- Initial scopes are read-only: `wallet:read` and `trace:read`. The wallet read route reuses AMLPro's existing wallet-intelligence service; trace reuses its existing trace service. Other API routes do not accept these scoped tokens.
- Scope denial, token creation, authentication, wallet/trace access, and revocation are audited. Audit details contain the scope and resource metadata, never the bearer value or raw transaction response.
- Revocation is immediate: every scoped request looks up the token's digest and current revoked/expiry/account state.

## Endpoints

| Method | Route | Authentication |
| --- | --- | --- |
| POST | `/api/v1/tokens` | Existing session plus recent authentication |
| GET | `/api/v1/tokens` | Existing session |
| DELETE | `/api/v1/tokens/{token_id}` | Existing session plus recent authentication |
| GET | `/api/v1/tokens/wallet/{network}/{address}?pages=2` | Bearer token with `wallet:read` |
| POST | `/api/v1/tokens/trace` | Bearer token with `trace:read` |

Creation body: `{"name":"CLI read access","scopes":["wallet:read"],"expires_in_days":30}`. The create response is the only response containing the plaintext token. Treat it as a password and store it only in an approved secret manager on the client side; AMLPro does not display it again.

## Not included

Passkeys/WebAuthn, token-management UI, additional scopes, organization-wide tokens, client-side export auditing, and production validation are not part of this backend increment. Do not infer that unlisted routes accept scoped tokens. S1.13 stays in progress until these remaining criteria have their own review and evidence.
