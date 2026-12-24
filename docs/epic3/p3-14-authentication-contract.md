# P3-14 authentication contract and verification

## Manual reset

Migration `20261224_0016` adds `evalforge.users.password_reset_at` (nullable
`timestamptz`). The authorized operator must change `password_hash` and set
`password_reset_at` in the **same database transaction**. `manual_password_reset`
in `app/auth/reset_cutoff.py` performs both assignments with a database clock
timestamp and flushes them together. The caller must commit the transaction;
password hashes must be produced by `hash_password`. No public reset route is
available. Never update the password hash alone. A failed transaction must roll
back both fields.

Bearer tokens carry signed `auth_time` (server issuance for login; original
refresh-family creation time for rotation). Older tokens without this claim use
signed `iat`. Refresh families use the earliest persisted `created_at` in their
family. Browser sessions use their linked refresh family. For credentials from
before a reset, validation fails at `password_reset_at + 90 minutes` or at their
original expiry, whichever occurs first. Rotation keeps the family expiry and
lineage. Fresh login starts a new family and receives the normal lifetimes.
Clock comparisons use UTC; the reset timestamp uses PostgreSQL's clock.

## Browser CSRF

`GET /auth/web/csrf` requires an active browser session and returns a token
bound to that opaque session. Cookie-authenticated evaluation mutations and
logout require both the configured frontend Origin and `X-CSRF-Token`.
Bearer-authenticated evaluation requests retain their bearer contract and do
not require a CSRF token. The Next.js same-origin proxy forwards the token; the
frontend fetches it before mutations. Login and signup use the existing Origin
check because no authenticated session exists yet.

## Browser lifetime and signup

The existing browser session is a fixed-life server record. On expiry, the user
signs in again; there is no approved seamless renewal contract. Signup commits
the account and Owner membership before trying automatic sign-in. If sign-in
fails, `authenticated:false` sends the user to login with an account-created
message. The frontend does not retry signup.

## Verification still required

PostgreSQL-backed reset, refresh rotation, CSRF, signup rollback, tenant
isolation, and role tests must pass against a migrated disposable database.
HTTPS browser tests must verify cookie attributes and expiry behavior. These
checks are required before P3-14 acceptance.
