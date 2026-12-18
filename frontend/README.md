# EvalForge frontend foundation (P3-02)

Requires Node 24 LTS and Corepack. From `frontend/`, run `corepack pnpm install --frozen-lockfile`, `corepack pnpm dev`, then open http://localhost:3000. Run `corepack pnpm api:generate` after backend schema changes. Run `corepack pnpm typecheck`, `lint`, `format:check`, `test`, `build`, and `test:e2e` for checks. Playwright needs `corepack pnpm exec playwright install chromium` once. Set `API_INTERNAL_ORIGIN` from `.env.example` for future server-side FastAPI calls. It must never be exposed with `NEXT_PUBLIC_`.

## Current boundary

Public login and register routes are explicitly nonfunctional. Every `/t/[tenantId]/*` route renders a blocked server page. The `Shell` component is ready for a verified `VerifiedContext`, but no production route supplies one. Direct URLs, browser storage, and fixture data never grant access.

Future `GET /api/v1/me/tenants` returns `{items: {tenant_id, tenant_name, role, status:'active'}[]}` for the authenticated user. This contract is a frontend integration seam, not an existing API. The server must validate the session, fetch memberships, and supply `VerifiedContext`; on switch, cancel and remove previous tenant queries, clear tenant UI state, then render the new tenant. The backend remains the authorization authority.

The future same-origin BFF exchanges credentials with existing FastAPI auth endpoints server-side. Store backend access and refresh tokens only in a server session keyed by an opaque HttpOnly, Secure, SameSite cookie. Validate Origin/CSRF for mutations, rotate session identifiers, and avoid caching personalized responses. No token or secret enters browser storage, public environment variables, or client props. Cookie/session lifecycle is not implemented in this issue.

`serverRequest` is a server-only API transport with response schema validation and normalized errors. FastAPI OpenAPI is authoritative; generate types with `corepack pnpm api:generate` using the configured local backend. The generated file is checked in and contains public API shapes only. The backend has two error shapes: auth `{detail}` and domain `{error:{code,message}}`; the transport maps by HTTP status and never reflects sensitive details.

Design follows `../docs/epic3/p3-01-experience-design.md` and `p3-01-wireframes.md`. Theme defaults to light; dark theme is available in the reusable shell. Results remain inside Runs, and evaluation workspace inside an assignment. Rubric/assignment permissions await P3-10.

## Dependency decisions

Next 16.5.3 supports React 19.3.1 and Node >=20.9. TypeScript 5.9.3 is the latest version compatible with both `eslint-config-next` 16.5.3 and `openapi-typescript` 7.13.0; TypeScript 7.1.2 is available but exceeds their peer ranges. Tailwind 4.3.5 uses its PostCSS plugin. Node 24 LTS is the local/CI runtime. No Docker is provided per the local-machine deployment decision. Table/chart/Zustand packages are deferred until used. Radix Dialog is the locally owned accessible drawer primitive. The lockfile pins transitive versions.

The scripts select Next's supported webpack mode because the local Turbopack CSS worker cannot bind a port in this workspace; the production webpack build passes. This is a build-tool deviation, not a runtime API change.
