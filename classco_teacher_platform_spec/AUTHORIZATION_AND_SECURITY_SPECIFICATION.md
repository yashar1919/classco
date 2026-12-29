# ClassCo Authorization and Security Specification

## Identity

The authenticated user account resolves exactly one teacher tenant in V1. Client-supplied teacher IDs are ignored for authorization. Every tenant query includes tenant scope and every cross-tenant foreign key is enforced by PostgreSQL.

Milestone 2 decisions: V1 uses a separate `tenants` UUID, a one-to-one
teacher profile for the owner account, and a membership table so additional
users and roles can be added later. The initial login identifier is a
normalized email address. Email verification and password recovery remain
pending external-provider integrations; registration does not claim that an
email has been verified.

## Browser authentication

Use secure server-side sessions with hashed session identifiers, expiry, revocation, rotation after login, logout-all-sessions support, Argon2id password hashing, login rate limits, password reset tokens, and verification state. Cookie-authenticated mutations require CSRF protection.

Production configuration must reject missing or weak secrets. Secrets never appear in logs, error responses, or audit payloads.

Milestone 2 stores sessions in PostgreSQL. The browser receives an opaque
random session cookie and a separate CSRF cookie; only SHA-256 token hashes
are persisted. The CSRF value is session-bound and is required in
`X-CSRF-Token` for cookie-authenticated mutations. Session cookies are
HttpOnly, path-scoped to `/api/v1`, SameSite-configured, and Secure in
production.

## Authorization

Resource access requires authenticated tenant ownership. Financial posting, refunds, manual adjustments, audit access, exports, and automation configuration are explicit permissions even though V1 has one teacher role. This avoids embedding an unchangeable assumption in the domain.

Workers use separate service identities and receive only the operation and tenant scope required by a job. Provider webhooks authenticate using provider signatures, timestamp/replay checks, and idempotent event IDs.

## Data protection

Logs redact credentials, session tokens, full SMS bodies, and unnecessary phone numbers. Provider failures expose sanitized error codes only. Backups and production databases must use encryption controls supplied by the deployment environment.

## Abuse controls

Rate-limit login, password reset, manual SMS, bulk automation, and provider callbacks. Manual messages require recipient confirmation. Promotional and transactional messages are distinct. Opt-out suppression takes precedence over automation.

Login and registration rate limiting is a deployment concern in Milestone 2:
place the API behind a reverse proxy or gateway with per-IP and per-account
limits before production exposure. An in-process limiter is intentionally not
used because it would not be reliable across multiple backend instances.

## Security acceptance

- Teacher A cannot access Teacher B records by changing any UUID.
- A revoked session cannot call protected endpoints.
- A reused webhook event does not repeat a financial or messaging action.
- A malformed webhook cannot create a message or payment.
- No secret, password, token, full SMS body, or raw provider payload appears in application logs.
