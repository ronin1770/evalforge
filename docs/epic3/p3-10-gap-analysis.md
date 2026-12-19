# P3-10 gap analysis and implementation backlog

## Backend implementation update (2026-12-19)

The issue table below is the original backlog. I3–I7 and I9 now have **Implemented-in-source** backend foundations in `app/api/v1/evaluations.py`, `app/db/models/evaluation.py`, `app/tenancy/permissions.py`, and migration `20261219_0013_evaluation_foundation.py`. Server drafts are now authorized by the user and exposed through `PUT /api/v1/tenants/{tenant_id}/evaluation-queue/tasks/{task_id}/draft`; the earlier local-only constraint is superseded for backend capability. Frontend integration is still pending. PostgreSQL integration tests passed against a fresh disposable migrated database, including cross-tenant access, direct-object denial, identity-bearing result denial, duplicate assignment, stable neutral order, immutable versions/submissions, idempotent replay and role revocation. Frontend integration remains unverified. I1, I2 and I8 remain follow-up work. P3-09 remains **Blocked**.

Approved decisions supersede questions 7 and 8 below: Evaluator access to identity-bearing experiment/run/result routes is denied at backend permission checks, while Owner/Admin and Viewer access is explicit. V1 blind review protects structured metadata only; prompt and response text are preserved and may contain model names. This residual content risk must be visible in release documentation.


Status: documentation proposal, not approval. Facts and journey evidence are in [the inventory](p3-10-api-inventory.md). Contracts are in [the API proposal](p3-10-api-contracts.md). No application or schema change is part of P3-10.

## Complete missing-API and extension inventory

| ID | Capability and impact | Status | Recommendation / dependency / priority |
|---|---|---|---|
| I1 | Browser signup can commit an account then return `authenticated:false`; browser memberships returns identity, role and tenant but no explicit effective permissions; no browser `/me`. Current auth/recovery routes otherwise exist (`app/api/v1/web_auth.py:103-175`; `auth.py:321-389`). | **Extension Required** | Define recovery path for committed signup without cookie; add `/auth/web/me` or make memberships the documented session bootstrap; expose server-derived permissions if needed. Preserve token API. P1; before frontend live auth integration. Email verification is not implemented; decide whether required. |
| I2 | Dataset, experiment, run and result lists return arrays; wireframes call for search, filters and paging (`app/api/v1/datasets.py:89-105`; `experiments.py:110-128`; `experiment_runs.py:98-112,122-149`). | **Extension Required** | Add optional query filters/pagination with compatible defaults, or explicitly cap and filter client-side. P2; independent of evaluation. |
| I3 | No rubric list, draft editor, version preview or publish API or model. | **Proposed** | Add rubric and immutable version storage/CRUD; publish validation and optimistic concurrency. P0; depends on M1, RBAC decision. |
| I4 | No assignment creation, one-reviewer invariant, task identity, cancellation or reassignment API/model. | **Proposed** | Add assignment administration and one task per assigned response; pin published rubric and response snapshot. P0; depends on I3, M2. |
| I5 | No reviewer-scoped queue, task counts, filtering or task detail API. Frontend derives state from local storage (`frontend/src/lib/queue.ts:36-105`). | **Proposed** | Add queue/task read projection with opaque task IDs and neutral labels. P0; depends on I4, I7. |
| I6 | No authoritative final submission or history/detail API. Local draft is intentional (`evaluation-workspace.tsx:202-236`). | **Proposed** | Add idempotent final submit and read-only own history. No server draft write in this issue set. P0; depends on I3-I5 and M3. |
| I7 | Existing result response exposes model linkage IDs; P3-09 has only frontend masking and is not accepted (`app/api/v1/experiment_runs.py:57-73`; `docs/epic3/p3-09-acceptance-matrix.md:1`). | **Blocked** | Build distinct evaluator projection, server-owned order, stable neutral labels, API boundary redaction and leakage/IDOR tests before production blind evaluation. P0 security gate; core projection depends on I4 and M2; final leakage gate also covers I5-I6. |
| I8 | P3-09 browser journeys, axe, manual accessibility and role audit are incomplete (`p3-09-acceptance-matrix.md:5-33`). | **Blocked** | Complete P3-09 checks after backend contract integration; acceptance stays blocked until evidence exists. P0 release gate; depends on I7 and frontend integration. |
| I9 | Existing `evaluation:perform` permission has no rubric/assignment management companions; existing RLS is tenant-scoped, not reviewer-scoped (`app/tenancy/permissions.py:8-51`; Alembic `0007:239-261`). | **Extension Required** | Add management permissions, enforce active membership and reviewer ownership in service/query/RLS; audit role changes and reassignment. P0; before I3-I7 activation. |

## Architecture decisions requiring approval

1. **Blind scope:** proposed default is no unblinding through evaluation APIs for any role. Managers can inspect existing operational results under current `result:read`; that is a separate route/context. Decide whether a future explicit unblind action is needed. If yes, define authorization, timing, audit and new projection before implementation.
2. **Reviewer policy:** manual assignment, one active reviewer per response within a tenant, including across assignment batches. Decide whether completed responses may be reassigned, and whether prior submission stays visible to the original author. Proposed default: completed tasks cannot be reassigned; cancellation retains audit/history.
3. **Rubric policy:** numeric scale and pass/fail are proposed; weights are positive and sum to 100 for a published version. Decide whether N/A and Unable to Verify remove weight from aggregate, and whether aggregation is required at all. No aggregate score is promised in this contract.
4. **Response snapshot:** proposed default is to pin prompt/context/response text plus content hash when assigning; model identity stays in a restricted link. Confirm data retention and whether later result corrections should ever invalidate tasks.
5. **Session bootstrap:** choose whether `/auth/web/me/tenants` is sufficient or an explicit `/auth/web/me` is needed. Resolve committed-signup/failed-auto-login behavior without rolling back an existing account.
6. **Pagination:** choose cursor pagination for new evaluation lists; decide compatible additive pagination for existing arrays.
7. **Operational result access:** current `READ_RESULTS` is granted to Evaluators (`app/tenancy/permissions.py:31-47`), and the run-results schema includes model-linkage IDs (`app/api/v1/experiment_runs.py:57-73`). Even a redacted task can be correlated with operational results by content or timing. Decide whether production blind mode requires an additive restricted result projection/permission policy, separate reviewer accounts, or a narrower anonymity claim. Changing the existing route permission would be a breaking change and requires explicit approval and migration planning. P3-09 remains blocked until this is resolved.
8. **Identity embedded in user content:** raw prompt/response or run names may name a provider (`p3-09-blind-review-contract.md:15-20`). Decide whether to warn, scrub, exclude, or explicitly declare the blind guarantee limited to structured metadata. Proposed security gate prohibits identity-bearing run names and arbitrary metadata in evaluator projections; text-content leakage requires policy and tests.
9. **Email verification:** no verified-email field/flow was identified in inspected auth routes. Decide whether verification is a prerequisite for management or evaluation; it is not an existing guarantee.

## Implementation order and acceptance evidence

| Follow-up issue | Dependencies | Minimum acceptance |
|---|---|---|
| I1 browser auth contract hardening | none | Signup success/failure outcomes, current identity and role documented and tested; recovery and logout regression. |
| I2 optional operational list queries | none | Existing array response preserved by default; query/filter/pagination regression. |
| I9 permissions and tenant/reviewer authorization | policy approval | Matrix in `p3-10-rbac-matrix.md` enforced server-side; role-change and cross-tenant tests. |
| I3 rubric versions | I9, M1 | Draft edit, publish validation, immutable version and ownership tests. |
| I4 assignment lifecycle | I3, I9, M2 | Eligible completed nonempty response only; one reviewer constraint; pinned version/order; cancel/reassign conflict tests. |
| I7 blind projection foundation and leakage gate | I4, I9, M2; final gate after I5-I6 | No structured identity in queue/task/history or URLs/errors; direct object and role-change tests. |
| I5 reviewer queue | I4, I7 | Own tasks only; stable order, filters, pagination and counts. |
| I6 final submission/history | I3-I5, I7, M3 | Valid score schema; idempotent retry; read-only history; no seeded fake submission. |
| I8 P3-09 end-to-end acceptance | I5-I7 and frontend integration | Browser, accessibility, responsive, role and security evidence; P3-09 sign-off. |

Alternative to I3-I7 is leaving P3-04–P3-08 explicitly demo-only. It cannot satisfy production evaluation or blind-review acceptance. Backward compatibility: all new APIs use distinct paths; existing result API remains operational and may continue exposing model fields to existing authorized callers. Do not feed it to evaluator review screens.
