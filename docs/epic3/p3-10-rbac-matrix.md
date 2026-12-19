# P3-10 RBAC, ownership and blind-review boundary

## Backend implementation update (2026-12-19)

The matrix below describes the original proposal and baseline. The approved implementation adds `READ_IDENTITY_RESULTS`, `MANAGE_RUBRICS`, and `MANAGE_ASSIGNMENTS` in `app/tenancy/permissions.py`. Evaluator has no `READ_IDENTITY_RESULTS`; experiment and run readers, including result routes, now require it. Owner/Admin and Viewer retain identity-bearing operational reads. This is an intentional Evaluator permission change. Proposed evaluation RLS policies are in migration `20261219_0013_evaluation_foundation.py`, with reviewer-scoped task/draft/submission access and manager access. They passed evaluation lifecycle/RLS tests against a disposable PostgreSQL database. Production deployment and frontend integration remain unverified. Natural-language prompt/response content is preserved and may reveal names. P3-09 remains **Blocked**.


**Verified:** roles are `owner`, `admin`, `evaluator`, `viewer`; permission constants and grants are in `app/tenancy/permissions.py:8-51`. Tenant route authorization uses `app/api/v1/authorization.py:32-67` and `app/tenancy/access.py`. Current `READ_RESULTS` is granted to all four roles, and `PERFORM_EVALUATIONS` to Owner/Admin/Evaluator. There are no existing rubric, assignment or evaluation endpoints. Existing RLS policies in `alembic/versions/20261211_0007_epic2_schema_rls.py:231-261` are tenant-context policies, not reviewer-specific authorization.

**Proposed, requiring approval:** add `rubric:manage`, `assignment:manage`, `evaluation:read_own`, `evaluation:submit_own` (or map the last two to existing `evaluation:perform`). Grant management to Owner/Admin only. Do not infer these permissions from a browser role string. The matrix below governs proposed endpoints; existing routes retain their current checks. “Own task” means a pending task currently assigned to the authenticated user. “Own submission” means an immutable submission authored by that user; access still requires active tenant membership. Viewer remains read-only for operational resources and has no evaluation queue/history access in the P3-01 navigation design.

| Resource/action | Owner | Admin | Evaluator | Viewer | Server check |
|---|---|---|---|---|---|
| Tenant read / update / lifecycle | read, update, lifecycle | read, update | read | read | Existing permission matrix; Owner lifecycle. |
| Membership/directory | manage all | manage non-owner | none | none | Existing membership permission and owner constraints; no self-elevation. |
| Dataset/item read | yes | yes | yes | yes | Active tenant membership. |
| Dataset/item/import write | yes | yes | no | no | Existing management checks in dataset services. |
| Provider configuration read/write | yes | yes | no | no | Existing `experiment:manage`; secrets never serialized (`provider_configurations.py:137-165`). |
| Experiment/run/result read | yes | yes | yes | yes | Existing `experiment:read`/`result:read`. Operational result route exposes model linkage; do not reuse for blind review. |
| Experiment create/update, run launch | yes | yes | no | no | Existing `experiment:manage`. |
| Rubric list and published version detail | list/detail | list/detail | pinned version detail only | no | Proposed version visibility and tenant/task scope; task payload embeds the pinned version. |
| Rubric draft create/update/publish | yes | yes | no | no | Proposed `rubric:manage`, revision check. |
| Assignment admin list/create/cancel/reassign, mapping | yes | yes | no | no | Proposed `assignment:manage`; active reviewer eligibility and response ownership. |
| Blind queue/task read | own | own | own | no | `evaluation:read_own`, active task generation and active membership. |
| Final submit | own | own | own | no | `evaluation:submit_own`, task ownership, immutable pins, state and revision. |
| Submission history/detail | own | own | own | no | Original author and tenant; active membership. Peer details require separate policy/API. |
| Unblind through evaluation API | no | no | no | no | Proposed default: no such endpoint. Existing operational result view remains separately authorized. |

## Enforcement requirements

1. Authenticate user; load active tenant and membership from database for each request. Deny suspended/deactivated tenant access by existing tenancy rules. Recheck membership and task ownership inside every write transaction, because roles can change after a queue page loads. Never accept `role`, `reviewer_id` or `tenant_id` from request body as authority; requested reviewer on assignment creation is validated against active membership.
2. On every new table set `tenant_id NOT NULL`, composite tenant-aware foreign keys, `ENABLE ROW LEVEL SECURITY`, and `FORCE ROW LEVEL SECURITY`. Set transaction-local `evalforge.tenant_id` and `evalforge.user_id` via existing context helpers. Add explicit policies for manager writes and reviewer read/submit scope. A tenant-only RLS predicate is insufficient for scores and history: it would expose peers to any tenant user able to query the table. Application authorization remains necessary even with RLS.
3. Queue/task/submission queries must start from authenticated user and active assignment generation, then join only same-tenant rows. For another user's task or any cross-tenant ID, respond 404. For known own tenant but inadequate action permission, respond 403. Reassignment closes the old task generation; the former reviewer loses task read, while authored immutable history remains subject to the approved history policy.
4. Use separate serializers/query selections: manager assignment view can contain restricted response/model mapping; evaluator views may contain only the allowlisted blind fields in `p3-10-api-contracts.md`. Avoid ORM object dumps, nested result objects, raw metadata, `response_id`, provider IDs, model names, provider error strings, identity-bearing run names and link URLs. Neutral labels and presentation order come from server-persisted fields, never client sorting. Do not reveal mapping via counts, order, errors, request IDs, cache keys or logs accessible to evaluators.
5. Record publish, create, cancel, reassign and submit audit events with actor, tenant, resource, timestamp and safe change reason. Keep restricted mapping out of evaluator-visible audit/error payloads. Operational manager access to result data is not an evaluation unblind permission. Existing `READ_RESULTS` also grants Evaluators operational access; this permits correlation with blind content and is an unresolved security blocker, not a guarantee of anonymity.

## Security acceptance tests (I7 gate)

| Case | Required outcome |
|---|---|
| Evaluator reads queue, task, history list/detail | Every serialized field and nested object lacks structured model/provider identity and raw response IDs; neutral label/order stable across reloads and pagination. |
| Direct-object access using another task, submission, assignment or tenant UUID | 404 without existence clues, even if the user can read operational results elsewhere. |
| Viewer or nonmember requests queue/submit | 403 for known own tenant Viewer; 404 for foreign tenant/resource; no data. |
| Reviewer role or membership revoked between GET and POST | Submit denied after transaction recheck; no submission committed. |
| Concurrent create/assign/submit/reassign | DB uniqueness/revision constraints maintain one active reviewer and one final submission; safe 409/412 response. |
| Response text, prompt, run name, errors and URLs contain a provider name | Projection has no structured leak; content policy decision and corresponding tests must close remaining content leak before blind approval. |
| RLS session context absent or wrong | New tables fail closed; service cannot read or write cross-tenant or peer submissions. |

**Blocked:** P3-09 remains unaccepted (`docs/epic3/p3-09-acceptance-matrix.md:1-33`). No server-side evaluation protection or leakage test currently exists, and Evaluator access to identity-bearing operational results remains unresolved; this matrix is a required implementation specification, not an implemented guarantee.
