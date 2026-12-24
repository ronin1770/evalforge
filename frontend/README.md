# EvalForge frontend

Requires Node 24 LTS and Corepack. From `frontend/`, run `corepack pnpm install --frozen-lockfile`, `corepack pnpm dev`, then open http://localhost:3000. Run `corepack pnpm api:generate` after backend schema changes. Run `corepack pnpm typecheck`, `lint`, `format:check`, `test`, `build`, and `test:e2e` for checks. Playwright needs `corepack pnpm exec playwright install chromium` once. Set `API_INTERNAL_ORIGIN` from `.env.example` for future server-side FastAPI calls. It must never be exposed with `NEXT_PUBLIC_`.

## Authentication

Login, signup, recovery and reset screens use the same-origin `/api/auth/*` proxy to call FastAPI browser-auth endpoints. The backend stores an opaque session hash linked to a revocable refresh record. The browser gets a Secure, HttpOnly, SameSite cookie and no bearer token. Protected workspace routes fetch current memberships from the backend and fail closed on missing or revoked sessions. Configure the FastAPI `FRONTEND_PUBLIC_ORIGIN` to exactly match the frontend origin. HTTPS is required for Secure cookies outside localhost. Signup and recovery contracts are detailed in `../docs/epic3/p3-03a-signup.md`, `p3-03b-recovery.md`, and `p3-03c-session-memberships.md`.

The workspace dashboard and other authenticated sections currently show placeholders. Authentication and recovery require migrated PostgreSQL, SMTP configuration, and end-to-end verification before P3-03 is complete.

`serverRequest` is a server-only API transport with response schema validation and normalized errors. FastAPI OpenAPI is authoritative; generate types with `corepack pnpm api:generate` using the configured local backend. The generated file is checked in and contains public API shapes only. The backend has two error shapes: auth `{detail}` and domain `{error:{code,message}}`; the transport maps by HTTP status and never reflects sensitive details.

Design follows `../docs/epic3/p3-01-experience-design.md` and `p3-01-wireframes.md`. Theme defaults to light; dark theme is available in the reusable shell. Results remain inside Runs, and evaluation workspace inside an assignment. Rubric/assignment permissions await P3-10.

## Dependency decisions

Next 16.5.3 supports React 19.3.1 and Node >=20.9. TypeScript 5.9.3 is the latest version compatible with both `eslint-config-next` 16.5.3 and `openapi-typescript` 7.13.0; TypeScript 7.1.2 is available but exceeds their peer ranges. Tailwind 4.3.5 uses its PostCSS plugin. Node 24 LTS is the local/CI runtime. No Docker is provided per the local-machine deployment decision. Table/chart/Zustand packages are deferred until used. Radix Dialog is the locally owned accessible drawer primitive. The lockfile pins transitive versions.

The scripts select Next's supported webpack mode because the local Turbopack CSS worker cannot bind a port in this workspace. The config uses Next's JavaScript TypeScript compiler API because its default CLI path could not parse `tsc --showConfig` in this workspace. The production webpack build passes.

# P3-04 evaluation demo

Open `/demo/evaluation/item-1` for a fixture-backed, mock-only workspace. No evaluation requests or server writes occur. Drafts and demo submissions use localStorage keys `evalforge:evaluation:v1:<tenant>:<evaluator>:<assignment>:<item>` (each segment URI encoded). The first fixture is submitted, the second is a draft, and the remaining items are untouched. In development, use **Reset demo fixtures** at the bottom of the page to clear the current assignment's saved entries. Run `pnpm test`, `pnpm lint`, `pnpm typecheck`, and `pnpm build` from `frontend/`.

## P3-05 rubric prototype

Rubric management lives at `/t/<tenantId>/rubrics` within the authenticated tenant shell. All four verified roles can browse and preview. Owner and Admin can create, edit and publish local mock versions. Published versions are immutable; editing creates a single next draft. Rubric data uses the tenant-scoped `evalforge:rubrics:v1:<tenant>` localStorage key. Invalid stored data is left untouched and the UI enters a read-only fixture recovery state; unavailable storage keeps changes only in memory for the current session.

The reusable `RubricScoringDefinition` in `src/lib/rubrics.ts` carries immutable version IDs, stable criterion IDs, weights and numeric or labeled scales. P3-04's demo and its `evalforge:evaluation:v1` draft keys are unchanged. Later integration must supply server-owned rubric CRUD and authorization, assignment version pinning, and an explicit adapter from published scoring definitions to evaluation controls and saved review records. The prototype has no multi-user synchronization or server persistence.

## P3-06 assignment demo

The authenticated `/t/<tenantId>/assignments` route now uses the P3-10/P3-12
APIs through the same-origin HttpOnly-session proxy. It currently loads the
first 100 records per administrative list. The local-storage code described
below remains for prototype components and tests.

Assignments use versioned, tenant-scoped browser localStorage and deterministic fixture runs/reviewers. The repository rechecks selections and ownership when creating, reassigning, or submitting an evaluation. The tenant evaluation route uses the existing P3-04 scoring workspace and keeps drafts under its tenant, reviewer, run, and response key. Reassignment leaves the former reviewer's draft in place and starts the new reviewer's draft separately. The seed includes pending, in-progress, completed, and historically reassigned examples. Browser storage is a demo adapter: simultaneous tabs/users are not fully serialized, and fixture reviewer IDs need to match the signed-in demo user ID for that user's queue to contain work.

### My Evaluation Queue mock data

The authenticated `/t/<tenantId>/queue` route and blind task workspace now
read and write server records. The local queue described below remains a
prototype fixture, not the production route.

The tenant queue uses browser storage and the verified session user ID. On first visit, it seeds response-level tasks and two sample evaluations for that user. Queue rows use the assignment ID and response ID together; submitted evaluations open in read-only mode. Drafts remain scoped by tenant, reviewer, run, and response. Assignment changes and evaluation saves refresh the queue in the same tab. The sample run, dataset, and rubric relationships are frontend fixtures; production integration still requires server-side ownership checks and persistent assignment and evaluation APIs.
