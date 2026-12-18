# P3-03C — Browser session and current memberships

The same-origin Next.js proxy forwards only allowlisted browser-auth actions.
FastAPI stores the opaque browser-session hash, linked refresh-token hash and
expiry in PostgreSQL. The browser receives an HttpOnly, Secure, SameSite=Lax
`__Host-evalforge_session` cookie. Browser code receives no access or refresh
token. Mutation routes check the configured `FRONTEND_PUBLIC_ORIGIN`; the Next.js
proxy checks the incoming Origin. Logout revokes the linked refresh family.

`GET /api/v1/auth/me/tenants` exposes active server-verified memberships through
Bearer auth. The browser session variant includes `user_id` for the verified
frontend context. A missing or revoked session blocks workspace access.

Remaining verification: HTTPS browser E2E, session expiry, logout, reset-driven
revocation, cross-tenant route denial, CSRF rejection, and deployment cookie
behavior. The UI dashboard is a placeholder pending the dashboard feature.
