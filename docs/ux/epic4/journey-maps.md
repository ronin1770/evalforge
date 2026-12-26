# P4-01 role journeys — proposed UX map

Reviewed 2026-12-26. **Existing** means a route/API exists in source, not that the journey passed browser QA. **Proposed** means an EPIC 4 interface behavior. **Future** is outside current scope. Server resources remain authoritative; a client stepper may remember only navigation state and unsaved form input.

## Owner first use

| Stage | Existing support | Proposed next action and recovery |
| --- | --- | --- |
| Sign up / choose workspace | Browser signup creates tenant and Owner membership; `/workspaces` lists memberships | Show verified membership and role before entering a tenant. If the account was committed but auto-login fails, direct the user to sign in. If no membership, explain how access is granted. |
| Configure prerequisite | Backend provider configuration list and experiment selection; no Settings screen | Show provider readiness on dashboard. Link to browser configuration only when a browser-safe form exists; otherwise state operator action clearly. |
| Reach dashboard | Dashboard path is placeholder | Show one primary “Start evaluation” action and status of dataset, provider, experiment, run, rubric and assignment prerequisites. |

Returning Owner lands on dashboard with recent resources. First-use missing prerequisites lead to their owning screen. A 401 redirects to sign-in; 403 explains membership/role and offers workspace switch; network failure preserves entered fields and offers retry; 409/412 reloads current server state before proceeding. The post-signup session failure path, multi-tenant switching and provider credential entry need browser validation or contract decisions.

## Owner/Admin experiment and assignment

**Proposed state map:** Dashboard → Dataset (existing list/new/detail/import) → Model configurations (existing selector, management UI absent) → Experiment (existing create/detail) → Run (existing async trigger/history/detail/results) → Published rubric (existing draft/publish/version) → Eligible responses and reviewer (existing assignment creation) → Assignment progress (existing list/detail/progress).

The stepper marks saved server resources complete and lets users leave and return. A running experiment is a durable workspace stage with status, timestamp and a return link; it does not hold a modal open. Reviewers are selected manually, one per assignment. A returning manager resumes from an existing experiment/run rather than creating duplicates. Missing dataset/provider/published rubric blocks only the dependent step and links to the relevant screen. Run failure links to errors and allowed next actions; duplicate trigger response must be shown as an existing active run where server contract permits. Assignment conflict or ineligible response requires refreshing eligibility and preserving the unsubmitted selection where safe. A 403 stops mutations and offers permitted read-only navigation.

## Evaluator scoring

**Existing route path:** Queue → `/evaluation/{taskId}` → explicit `PUT /draft` → `POST /submissions` → submitted read-only task / own history. **Proposed UI:** status-filtered queue, visible task position and rubric version; response inspection followed by grouped criterion scores and rationale; a clear “Save draft” result and timestamp; submission review dialog listing missing/invalid criteria; success with “Next task” and history. Submission uses task and draft revisions and an idempotency key. The task remains server-owned; local unsaved edits need a leave warning.

Returning Evaluator opens an in-progress task with server draft. No tasks gets a meaningful empty state. A revoked assignment or 403 returns to queue with a clear explanation. A 412 reloads server draft and asks the user to reconcile edits; a network failure leaves inputs in place and retries only with the same idempotency key. Submitted history is read-only. Structured model/provider data is hidden; prompt/response text may still identify them.

## Viewer

**Proposed path:** Read-only dashboard → permitted experiments → run status/results. No create, trigger, rubric edit, assignment or scoring control. The current Dashboard is a placeholder and the current Assignments sidebar link contradicts this path. An empty tenant shows “No experiments yet” with no creation action. A 403 removes the inaccessible entry point and gives a safe route back. Network failure offers retry; run partial failure is labeled without implying complete results. Viewer has identity-bearing result read permission, so the Viewer result page is separate from evaluator blind review.

## Recovery checks shared by all journeys

Test first use, return visit, missing prerequisite, role change, expired session, cross-tenant URL, network loss, 409/412 conflict, partial run failure and browser restart. At each stage display the server resource name, status and link; never mark a stage complete solely because a client control was clicked.
