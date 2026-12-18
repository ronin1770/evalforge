# P3-03B — Password recovery

`POST /api/v1/auth/password-recovery` accepts an email and returns the same
202 response for known and unknown accounts. Configurable SMTP sends a link
with a 60-minute secure random token; only its SHA-256 digest is stored.
`POST /api/v1/auth/password-reset` accepts token and password and consumes the
token once. Password update, token consumption, refresh-session revocation, and
audit recording share a transaction. Existing access tokens can live until
their normal 15-minute expiry.

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM_ADDRESS`, `SMTP_USE_TLS`, optional
`SMTP_USERNAME`/`SMTP_PASSWORD`, and `PASSWORD_RESET_BASE_URL`. The base URL
must use the frontend's trusted HTTPS origin in deployment. Mail failures are
logged without exposing account existence to the requester.

Remaining verification: SMTP test server delivery, known/unknown public response
equivalence, expiry/replay/concurrent consumption, old password rejection, and
refresh-session revocation against a migrated disposable PostgreSQL database.
