# P3-12 implementation status

P3-12 extends the P3-10 foundation. The canonical tables remain
`evaluation_assignments`, `evaluation_tasks`, `evaluation_drafts`,
`evaluation_submissions`, `rubric_versions`, `model_responses`, `memberships`,
and `audit_logs`. No parallel review record or blind-mapping table was added.

## Routes and contracts

Existing P3-10 routes retained:

- `POST/GET /api/v1/tenants/{tenant_id}/evaluation-assignments`
- `GET /evaluation-assignments/{assignment_id}`
- `POST /evaluation-assignments/{assignment_id}/tasks/{task_id}/reassign`
- `GET /evaluation-queue/summary`, `GET /evaluation-queue/tasks`,
  `GET /evaluation-queue/tasks/{task_id}`
- `PUT /evaluation-queue/tasks/{task_id}/draft` and
  `POST /evaluation-queue/tasks/{task_id}/submissions`

New manager routes under the same tenant base:

- `GET /evaluation-eligible-responses`: completed, nonempty responses from
  completed runs; optional run and rubric-version filters; bounded cursor page.
- `GET /evaluation-reviewers`: active Owner, Admin and Evaluator memberships.
- `GET /evaluation-progress`: submission-derived totals and reviewer groups.

Assignment creation retains the P3-10 request shape
`{run_id,rubric_version_id,items:[{response_id,reviewer_id}]}`. All items must
name one reviewer. `Idempotency-Key` is optional and scoped to tenant, actor,
and a canonical payload hash. The database stores the key and hash on the
assignment and serializes creation on the tenant row. Reassignment keeps the
task ID, blind label, order and response snapshot; it moves the task to a new
single-reviewer parent assignment and deletes its former reviewer's draft.
Submitted tasks cannot be reassigned.

Evaluation routes accept the existing bearer token or the HttpOnly web session.
Cookie-authenticated mutations require the configured frontend Origin. The
frontend forwards its session cookie through a same-origin route handler; it
does not expose the cookie value to browser JavaScript. Blind task DTOs hide
structured model/provider fields. Prompt and response content is verbatim and
may reveal model identity.

## Verification limits

The unit/API tests, frontend tests, typecheck, lint and production build pass.
Alembic upgrade and downgrade SQL render. The PostgreSQL integration fixture
requires `TENANT_TEST_DATABASE_URL` and `TENANT_TEST_ADMIN_DATABASE_URL`, which
are unavailable in this workspace. Migration execution, RLS behavior,
concurrent creation, reassignment/submission races, and the end-to-end browser
journey remain unverified. P3-12 is not complete.

Downgrading after assigning one response under multiple rubric versions can
fail when the older, stricter `(tenant_id, response_id)` uniqueness index is
restored. Preserve or archive that data before a downgrade.

The assignment UI currently loads the first 100 records of each administrative
list. Older human-evaluation overview and history prototype routes still use
browser fixtures; P3-06 assignment and P3-07 queue entry points use the API.
