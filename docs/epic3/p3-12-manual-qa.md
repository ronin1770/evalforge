# P3-12 manual QA

Run these checks against a disposable, migrated PostgreSQL environment. Record
the result of each step as **Pass**, **Fail**, or **Blocked**, with the HTTP
status, relevant IDs, and a screenshot or response excerpt. Use two tenants
(A and B), an Owner or Admin in A, two Evaluators in A, a Viewer in A, and an
Owner in B. Keep all credentials and session cookies out of the QA record.

## Prepare reviewable data

1. Sign in as the Owner or Admin in tenant A using the browser web session.
2. Create and publish a rubric with at least one required criterion. Record its
   published version ID.
3. Run an experiment to completion with at least three successful, nonempty
   model responses. Also retain a failed, pending, or empty response if
   available. Record the run and response IDs.
4. Confirm both Evaluators have active tenant A memberships. Keep one response
   unassigned for the concurrency check.

## Assignment and eligibility

5. Open **Assignments → Create assignment**. Confirm completed responses from
   the completed run are selectable and failed, pending, empty, or reserved
   responses are not. Check `GET /api/v1/tenants/{A}/evaluation-eligible-responses`
   with and without `run_id` and `rubric_version_id` filters.
6. Select two responses, one published rubric version, and Evaluator 1. Create
   the assignment. Confirm one assignment appears with two tasks and one
   reviewer. Record its assignment and task IDs, labels, and order.
7. Reload the page and revisit the assignment detail. Confirm task IDs, blind
   labels, and order are unchanged. Try creating the same response/rubric pair
   again; expect HTTP 409 `assignment_conflict` and no extra task.
8. Send a creation request with an unpublished or archived rubric, an inactive
   reviewer, mixed reviewer IDs, duplicate response IDs, or one ineligible
   response. Each request must fail without creating any tasks.

## Authentication and authorization

9. With the browser session, open the assignment list, reviewer queue, and
   blind task. Confirm the browser can load them without reading the HttpOnly
   cookie in JavaScript. Repeat a permitted request with a bearer token.
10. For a cookie-authenticated mutation, send a request with a missing or
    foreign `Origin`; expect HTTP 403 and no mutation. Repeat with the
    configured frontend Origin; expect the normal authorized result.
11. As Evaluator 1, open **My evaluation queue**. Confirm it contains only
    assigned tasks. As Evaluator 2, attempt Evaluator 1's task URL; expect
    HTTP 404. As Viewer, expect the queue and blind task to be unavailable.
12. Try tenant B IDs in tenant A requests and tenant A IDs in tenant B
    requests. Confirm no cross-tenant object or reviewer identity is returned.
    Repeat the critical reads with the application database role and tenant
    RLS context to verify database denial, not only API denial.
13. As an Evaluator, inspect blind task JSON, nested rubric fields, errors,
    queue items, pagination cursors, run results, experiments, exports, and
    model configuration routes. Structured provider/model identifiers and raw
    response linkage must not be accessible through authorized routes. Prompt
    and response text must match the original content byte for byte; text may
    itself name a model.

## Reassignment, submission, and progress

14. Before submission, reassign one task to Evaluator 2. Confirm its task ID,
    label, order, prompt, and response text remain unchanged. It should leave
    Evaluator 1's queue and appear only in Evaluator 2's queue, under a
    single-reviewer parent assignment. Check the audit record for actor, old
    reviewer, new reviewer, and reason. A former reviewer's draft must not be
    visible to Evaluator 2.
15. Save a draft on a pending task. Check that the queue reports it as in
    progress while submitted counts and completion percentage remain
    unchanged. Submit through the canonical task submission route. Reload the
    queue and `GET /api/v1/tenants/{A}/evaluation-progress`; submitted and
    remaining counts must match committed submissions. Check assignment list
    and detail counts as well.
16. Open the submitted task and submission history. Confirm the read-only
    submission is available to its authorized reviewer. Try to reassign it;
    expect HTTP 409 `already_submitted`, unchanged task ownership, and no new
    assignment.
17. Cancel an open assignment containing both submitted and pending tasks.
    Confirm cancelled pending tasks disappear from queue and aggregate
    progress, while committed submission history remains available.

## Retry and race checks

18. Create an assignment with `Idempotency-Key: qa-p312-1`. Repeat the same
    request with items in a different order. Expect the same assignment ID and
    original creation response. Reuse the key with a changed payload; expect
    HTTP 409 `idempotency_conflict`.
19. Send two creation requests concurrently for the same response and rubric
    version. Expect exactly one assignment/task to commit and the other to
    return HTTP 409. Repeat using two different idempotency keys.
20. Race a submission against reassignment of the same task. Exactly one
    operation should win. If submission commits, reassignment must fail and
    the submitted reviewer must remain authoritative. If reassignment commits,
    the former reviewer must be unable to submit. Inspect task, submission,
    queue, progress, and audit records for agreement.
21. Repeat the full browser journey: Owner selects eligible responses → creates
    assignment → Evaluator signs in → sees own queue → opens blind task →
    scores and submits → Owner sees updated progress. Record any mismatch as a
    failure rather than marking P3-12 complete.

## Migration checks

22. On a disposable copy containing pre-P3-12 assignments and rubric versions,
    apply the P3-12 migration. Verify existing task IDs, labels, published
    rubric versions, and submissions remain readable and the new task rubric
    version values are backfilled.
23. Check the partial unique index on `(tenant_id, response_id,
    rubric_version_id)` for active tasks and the assignment idempotency index.
    Check the reviewer, manager submission-read, and manager draft-cleanup RLS
    policies with the application database role.
24. If a downgrade is required, test it only on disposable data. A downgrade
    can be blocked when one response has active tasks under multiple rubric
    versions, because the previous uniqueness index was stricter.

P3-12 passes acceptance only when every applicable check passes, including
PostgreSQL concurrency, RLS, browser session, and end-to-end checks.
