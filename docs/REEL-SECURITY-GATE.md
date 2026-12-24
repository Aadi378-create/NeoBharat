# Reel security and reliability gate (synthetic prototype)

This is an isolated candidate based on former demo hardening branch
`b5b33a08662722866cd3764e389e9c189aaf279e`. It is not a deployed release or
commercial finance product. Do not accept real financial/customer data, payments,
lending, or credentials in demo testing. No external API, Firestore service,
real payment, production load test, or device test was performed.

## What changed

- Flask JSON endpoints now set no-store for account/API data, no-sniff,
  clickjacking protection, referrer policy, restrictive API-document CSP and
  API permission policy; HSTS is only enabled in explicit HTTPS mode. These are
  not the independently hosted frontend's security headers.
- Bounded, locked request quotas for JSON API access, login source and HMAC'd
  normalized demo phone, signup and chat. The limiter is **per-process**, uses
  the socket peer rather than untrusted forwarded IP headers, and resets on a
  restart. A real ingress needs distributed throttling, trusted proxy config
  and abuse monitoring. Fail-safe rejection on key-capacity saturation.
- Unsafe browser methods reject untrusted Origin / cross-site and same-site
  Fetch Metadata. Default Vite loopback port 5173 is accepted only by loopback
  dev API. Use exact authorized frontend origins with server-only
  `NEOBHARAT_TRUSTED_ORIGINS` if changing host/port. This is a scoped CSRF
  guard, not a claim of production protection, especially with legacy clients.
- Session cookie retains HttpOnly/SameSite and operator-controlled Secure;
  expiry now 8 hours. Demo session secret random per process if unspecified.
  Configure independent server-only secret and verified TLS in any staged HTTPS
  environment (never add secrets to VITE_ variables).
- Synthetic transactions can supply an opaque Idempotency-Key. Atomic journal
  scoped by customer links the key to one canonical validated request and the
  first response. Same action replays return the same record; changed request
  under that key fails with 409. UI locks rapid duplicate submits, retains the
  same request key for unknown outcome within the tab, and separates confirmed
  recording from dashboard refresh. No real payment processor is used.
  Reload/browser close, long-term retention and real payment reconciliation
  would need a separate reviewed design. Keys are optional for compatibility
  with earlier synthetic API callers; a financial deployment would require
  a globally enforced payment-intent scheme.
- Older fixture tests could unintentionally sign in through an autouse mock
  and leaked SQLite connections on Windows; fixtures explicitly disable
  auto-auth and close connections. These are test integrity corrections.

## Requested criteria and evidence

| Check | Candidate status and limit |
|---|---|
| Secrets / environment | Provider keys read on backend; .env and credential filenames ignored. Tested source pattern scan, not deployed configuration. Old main has historic fixed demo session secret; never reuse it. No actual keys checked. |
| Auth and ownership | Phone/PIN demo accounts, signed sessions, customer/appointment ownership, prior authenticated profile and chat restrictions. Admin/MFA/RLS and operational revocation not implemented. |
| Password hashing | Werkzeug password/PIN hash and verifier; no plaintext credential returned. Six digits alone not production-grade authentication. |
| Input validation | Bounded body, strings/amounts/consent, timestamp normalization, SQL placeholders, apostrophe preserved; malformed and cross-account regressions. Not an exhaustive output/browser audit. |
| Rate limits | New per-process bounded demo gate. Shared infrastructure and stress tests outstanding. |
| Headers | New JSON/API response headers only; frontend host/CDN configuration unverified. |
| Git secrets | A redacted pattern scan across 156 unique text blobs from all local remote refs found example/placeholder and historical demo signing-key candidates, no high-confidence provider tokens/private keys. Binary/skipped files and actual secret validity not checked. |

## Reliability situations

- Double submit and interrupted response: four concurrent identical local
  synthetic requests create one ledger record; retry returns identical response.
  Frontend tests verify double-tap blocking and retry key reuse.
- Apostrophe in name: synthetic profile and ledger merchant preserved.
- Time zones: accepted timestamps must include a zone and are normalized to UTC.
  Physical booking/timezone UI behavior still needs a real-device test.
- Uppercase email / Apple relay / password-reset email: phone/PIN account model
  has no email path. Safe account recovery and deletion remain launch blockers.
- iPhone HEIC photo: no generic photo upload route observed; microphone is a
  different path and has not had real-device tests.
- 10,000 users: no controlled load run; do not claim production capacity.
  Single-process demo limiter/SQLite cannot certify distributed capacity.

## Advanced defensive criteria

- HTTP/2 rapid-reset and malformed proxy framing/request-smuggling: ingress
  server/CDN configuration and dependency updates needed if hosted; no harmful
  traffic used against a public service.
- Oversized username: no username identity; name bounded, phone exactly ten
  ASCII digits, body bounded. Unicode display names allowed, but any future
  federated/email identity needs consistent normalization.
- SAML, OAuth, JWT and OTP replay: no such authentication paths here; Flask
  signed session and local PIN instead. Future providers must be validated
  per their own security requirements.
- GraphQL / XML parser: no GraphQL or XML request route in reviewed app.
- Regex denial-of-service: simple bounded phone/PIN validators and bounded API
  request body; full NLP regex audit and adversarial performance not verified.
- Cache isolation: JSON account pages no-store; CDN/client cache behavior unverified.
- Proxy client IP trust: app does not accept caller-supplied forwarded-IP
  headers for quotas. Production edge and trusted-proxy strategy outstanding.
- Tenant-row security: owner checks and SQL parameters, not database-level
  RLS; SQLite synthetic-only store.
- CSPRNG tokens / comparison: Flask session secret from Python secrets,
  per-process keyed account identifiers, cryptographic browser UUID request
  IDs, framework password verification. Signed session cookie is not encrypted;
  it stores only customer identifier. At-rest encryption and production TLS
  are not certified.
- Prototype pollution: server accepts JSON dictionaries and explicit fields,
  not arbitrary merge into server configuration. JS/dependency audit remains
  needed; no comprehensive browser security assertion.
- Template injection: reviewed Flask API emits JSON, not user-controlled
  server templates; no comprehensive frontend injection scan.
- WebSocket origin/auth: no WebSocket route in reviewed Flask app.

## Verification

Cloud synthetic tests: 18 test functions, 36 subtests passed from the scoped
request-security, demo-boundaries, and appointment-authorization tests.
Frontend Vitest: two synthetic submission tests passed. Vite production build
succeeded. No broad complete regression suite, live production smoke,
financial operations, physical phone test or 10,000-client load exercise.

