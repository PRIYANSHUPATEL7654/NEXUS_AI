# Security and privacy

## Implemented controls

- Argon2 password hashing through `pwdlib`.
- Signed JWT bearer access tokens with configured expiration.
- Active-user check for protected APIs.
- Owner-filtered SQLAlchemy queries for user records.
- Cross-user lookups return `404` rather than revealing another owner.
- Pydantic request validation and bounded list/upload limits.
- File extension, MIME type and content-signature checks.
- Draft-review-approval boundaries for Money and Work imports.
- Allow-listed read-only Intelligence tools and run auditing.
- Owned, deduplicated in-app notification records.
- Exact production CORS origins.
- HTTPS frontend/API transport supplied by deployment platforms.
- Secrets excluded from Git, containers and frontend build output.
- Static security headers for the PWA host, including a strict Content-Security-Policy
  (Phase 11): scripts only from the site itself, the API as the only place it may call,
  no frames, no plugins. The build writes the API's origin into the policy.
- The same headers in the frontend Docker image, in every nginx location.
- API responses carry `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`,
  `Content-Security-Policy: default-src 'none'` and `Cache-Control: no-store` (Phase 11).
- Non-upload request bodies over 2 MB are refused with 413 before they are read (Phase 11).
- Scoped, hashed, expiring MCP keys that can only read or propose (Phase 9).

## Secret locations

| Secret | Correct location |
| --- | --- |
| Local PostgreSQL password | `backend/.env` only |
| Local JWT secret | `backend/.env` only |
| Docker learning secrets | ignored `deploy/compose.env` |
| Hosted database URL | Render secret environment field |
| Hosted JWT secret | Render secret environment field |
| CI deployment credentials, if later added | GitHub encrypted secrets |

`VITE_API_BASE_URL` is not a secret. It becomes visible in the browser bundle.
Never place a database URL, JWT secret or private token in a `VITE_` variable.

## Financial privacy boundary

NEXUS Money does not request bank, UPI, SMS inbox, payment-app, brokerage or
payment-initiation access. A user must explicitly enter, paste or upload data.
Imported items remain drafts until review and approval.

## AI privacy boundary

Basic summaries, quizzes, parsers, estimates, search ranking, document comparison,
recommendations and intent routing are deterministic local services. No owned
record content is automatically sent to a paid or external model.

With permission, document questions, summaries, key details, explained differences, quizzes, the tutor
and study plans use a model on the owner's computer. It reads saved documents and learning records there and nowhere else. AI results
are shown with their source, and details stay suggestions until the owner accepts them.
Withdrawing permission stops running AI work and deletes the search vectors. Saved summaries,
details, quizzes, tutor conversations and answers stay until the owner deletes them.
In Money the model also reads transactions, budgets, goals and questions, with long numbers hidden. It only suggests
categories, chooses a calculation and explains results. Code calculates every amount. Answers about money are not saved. The hosted site uses no model.

## Production checks

- Keep the GitHub repository private.
- Do not use wildcard production CORS.
- Use unique production and local JWT secrets.
- Do not reuse database passwords.
- Review provider access permissions.
- Rotate a secret immediately if it appears in Git history, logs or a
  screenshot.
- Do not upload real financial statements during a public portfolio demo.
- Use a dedicated demonstration account with synthetic data.

## Remaining hardening

The sign-in token stays in `localStorage`. The owner chose on 18 December 2026 not to move
it to an HttpOnly cookie now; the Content-Security-Policy is the defence against the script
injection that could read it.

Refresh-token rotation, account recovery, email verification,
malware scanning, durable object storage, managed backups, disaster recovery,
advanced monitoring and formal security review remain post-MVP work.
