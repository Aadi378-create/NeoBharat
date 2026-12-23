# NeoBharat — prototype safety and release readiness (2026-12-23)

**Scope:** HackOut academic prototype, not a licensed bank, account-opening product, investment service, financial advice, or a compliance certification. Use fictional adult demo profiles, fictional transactions, and isolated test data. No real payments, lending, investments, third-party calls, or account operations were performed in this review. Legal requirements vary by market; obtain appropriate review before any public product release.

## Changes verified with synthetic tests

- Session signing key: removed the checked-in fixed demo value. Configure a high-entropy server-only `NEOBHARAT_SESSION_SECRET` for persistent sessions; an unset value produces a separate random key per process, so sessions expire across restarts. Set `NEOBHARAT_HTTPS=1` only behind verified HTTPS to apply secure cookies. HttpOnly and SameSite=Lax are set.
- The customer collection now requires authentication and includes only the authenticated customer's own record, without credential material. Existing appointment authorization branch is its base.
- Signup demands explicit affirmative demo consent and a syntactically valid adult synthetic profile (18–120), with bounded, finite financial inputs. Non-string credentials are rejected. The public form no longer implies regulatory compliance.
- Synthetic transactions reject malformed/non-finite amounts, invalid timestamps or payment statuses; accepted timestamps normalize to UTC. New synthetic profile and transaction data remain in SQLite, rather than automatically duplicating phone, income, merchant and ledger data in Firestore. Existing remote copies, if any, were **not** inspected or deleted.
- Removed external Google Fonts stylesheet/preconnect requests from the main entry HTML; existing CSS fallback fonts remain. This is not a comprehensive asset or network audit.

## Six requested checks

| Topic | Prototype finding | Before any non-demo release |
|---|---|---|
| Fonts, imagery and licenses | Main HTML loaded externally hosted fonts; no root LICENSE found through the targeted connector check. No license verification performed for remaining source, assets, typefaces or dependencies. | Inventory all shipped assets and third-party dependencies, obtain applicable permissions/notices and an owner-approved project license. Do not assume third-party art is licensed because it is online. |
| Session recording, analytics, privacy | No analytics/session-replay implementation observed in the inspected entry and auth/dashboard files. Microphone and explanation features exist; end-to-end recording, retention, provider data processing and privacy behavior not fully verified. | Choose deliberately limited analytics; do not send account, transaction or chat contents to session replay. Establish consent and notice as applicable, deletion/retention and provider restrictions; verify microphone permission and revocation. |
| Minors | Adult-only synthetic signup is enforced server-side; a user assertion is not age verification. | Determine appropriate age checks and safeguards before real-use launch. Do not accept minors or actual sensitive data in this demo. |
| Uploads | Generic file uploads not found in the inspected routes; microphone input is not the same as accepting arbitrary files. | If uploads are introduced, constrain size/type, isolate access, inspect untrusted content, and use a retention/deletion policy. Verify all existing media paths before release. |
| Renewals / cancellation | No real subscriptions or recurring billing were identified in reviewed files; appointment cancellation is unrelated to paid subscriptions. Illustrative investing products in the demo are not actual offers. | Do not enable actual investment, collection, or recurring payment without relevant approvals and clear pricing/renewal/cancellation handling. |
| Commercial emails | No commercial-email sender or unsubscribe path was verified. | If introduced, establish the applicable permission, sender identification, opt-outs/suppression and audit trail before any sends. |

## Remaining launch blockers / unknowns

- Production session architecture, sign-in throttling/abuse safeguards, CSRF hardening, session revocation, account deletion, consent recordkeeping, authenticated recovery, secure multi-process configuration and complete access-control coverage remain unverified. Customer-supplied synthetic transactions are not independently verified banking records; do not present them as such.
- Review all flow and state changes, including payment UI copy, no external finance actions, retries and duplicate synthetic mutations; no regulated service is authorized or implemented by this work.
- For local demo testing force Firestore mock (`FIREBASE_USE_MOCK=1`) and omit configured third-party model credentials. A full test suite, frontend production build, real-device tests, dependency license or vulnerability scans, and external-provider checks were not run in this scoped pass.
- Prior appointment QA (auth and immutable ownership) remains part of the branch. Five additional synthetic Flask test cases cover session-key separation, customer list privacy, registration validation, transaction input/timezone validation and malformed login type. No actual customer data, external model, cloud database, banking rails or email was touched.
