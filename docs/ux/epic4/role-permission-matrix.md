# P4-01 role and tenant permission baseline

Source of truth: `app/tenancy/permissions.py` and the route dependencies in `app/api/v1/`. Reviewed 2026-12-26. A tenant is an isolated workspace boundary, not a role. All permissions require an active verified membership unless a route explicitly allows inactive metadata access.

| Capability | Owner | Admin | Evaluator | Viewer | Enforcement / UI implication |
| --- | --- | --- | --- | --- | --- |
| Read tenant, experiments and ordinary results | Yes | Yes | Yes | Yes | Result access does not imply structured provider/model identity. |
| Read identity-bearing run results | Yes | Yes | No | Yes | `READ_IDENTITY_RESULTS` protects `experiment_runs.py` reads. Evaluator review must use the blind task projection. |
| Create/update experiments and trigger runs | Yes | Yes | No | No | `MANAGE_EXPERIMENTS`; owner/admin experiment route. |
| Manage published/draft rubrics | Yes | Yes | No | No | `MANAGE_RUBRICS`; non-managers may browse published versions. |
| Create/cancel/reassign assignments | Yes | Yes | No | No | `MANAGE_ASSIGNMENTS`; hide Viewer Assignments navigation. |
| Score, save draft, submit, see own history | If assigned | If assigned | If assigned | No | `PERFORM_EVALUATIONS` plus `own_task` reviewer ID check; role alone is insufficient. |
| Manage memberships | Yes | Yes, except Owner membership changes | No | No | `MANAGE_MEMBERSHIPS`; Owner has owner-membership permission. No current settings UI. |
| Update tenant metadata | Yes | Yes | No | No | `UPDATE_TENANT`. |
| Deactivate/reactivate tenant | Yes | No | No | No | `MANAGE_TENANT_LIFECYCLE`. |

## Source-confirmed UI mismatches and boundaries

- `frontend/src/lib/navigation.ts` includes Assignments for Viewer, while `frontend/src/app/t/[tenantId]/assignments/[[...parts]]/page.tsx` permits only Owner/Admin for the manager screen.
- `frontend/src/components/server-human-evaluations-app.tsx` renders a queue link for Viewer even though the queue page denies Viewer.
- `frontend/src/lib/navigation.ts` advertises Dashboard and Settings despite both falling through to the placeholder route.
- A reviewer task projection hides structured provider/model identifiers; response and prompt text can still reveal identity. Do not promise complete anonymity.
- Assignment creation uses one reviewer for its response set and server checks eligibility. Completion-derived progress and revision/idempotency rules belong to backend contracts, not client-side status guesses.

This matrix describes source permissions, not tested production access. Cross-tenant denial, inactive membership, browser cookie/CSRF behavior and Viewer read-only presentation still require role-based browser/API verification.
