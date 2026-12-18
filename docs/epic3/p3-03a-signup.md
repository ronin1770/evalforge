# P3-03A — Atomic public signup

`POST /api/v1/auth/signup` accepts `name`, `email`, `password`, and `workspace_name`.
The backend chooses a URL-safe slug and returns `user_id`, `tenant_id`, and
`tenant_name`. It creates the active user, tenant, Owner membership, and audit
record in one transaction. The existing `/auth/register` contract is retained.

The browser uses `POST /api/v1/auth/web/signup` through the same-origin proxy.
It attempts to establish a server session after the signup transaction commits.
The response includes `authenticated`; when false, the browser returns to login
and must not retry signup. When true, it redirects to the new workspace dashboard.

Remaining verification: migrate a disposable PostgreSQL database, test duplicate
email and concurrent slug allocation, injected failures at every transaction
step, exactly one Owner membership and audit event, and signup session failure.
