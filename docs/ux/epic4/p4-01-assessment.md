# P4-01 assessment — competitive UX audit and design system

Status: assessment in progress, 2026-12-26. This is a repository, public-documentation and isolated synthetic-role browser baseline, not the completed P4-01 research/design handoff. The supplied P4-01 brief defines desired deliverables; its claims about product UX are hypotheses until verified.

## Scope and evidence

Reviewed the attached P4-01 brief, current frontend routes and components, frontend package dependencies, backend API routes and role permissions, existing EPIC 3 documentation, public vendor documentation, ten vendor-hosted screenshot images, public EvalForge pages and 28 authenticated synthetic-role captures in Chromium. No production data or user study was inspected. Populated critical flows and manual runtime accessibility remain unverified.

## Assessment artifacts

- [Competitive audit](competitive-audit.md) and [20 vendor-published image references](competitive-screenshot-index.md)
- [Current route inventory](current-screen-inventory.md), [backend role matrix](role-permission-matrix.md), and [UI state/contract audit](ui-state-contract-audit.md)
- [Four role journeys](journey-maps.md), [design system draft](design-system.md), [accessibility/responsive plan](accessibility-responsive-checklist.md), and [low-fidelity wireframe state map](wireframes/README.md)
- [Provisional gap backlog](ux-gap-backlog.md) and [decisions/open questions](decisions-and-open-questions.md)
- [Public-route Chromium observations and screenshots](runtime-public-qa.md)
- [Isolated Owner/Admin/Evaluator/Viewer browser observations and 28 screenshots](runtime-role-qa.md)

## Verified baseline

| Area | Current source evidence | Assessment |
| --- | --- | --- |
| Workspace entry | `frontend/src/app/workspaces/page.tsx`, `frontend/src/components/auth-form.tsx`, `app/api/v1/web_auth.py` | Registration sends `workspace_name`; backend signup creates a tenant and Owner membership, then tries to create a browser session. A membership list supports selecting an existing workspace. Live recovery for a committed account without session needs validation. |
| Navigation | `frontend/src/lib/navigation.ts`, `frontend/src/components/shell.tsx`, `frontend/src/app/t/[tenantId]/[section]/page.tsx` | Role-filtered sidebar and a mobile dialog exist. Dashboard and Settings links resolve to a generic “section is being prepared” page. Viewer is shown Assignments, but the assignments page rejects Viewer access. |
| Dataset and experiments | `frontend/src/app/t/[tenantId]/datasets/[[...parts]]/page.tsx`, `experiments/[[...parts]]/page.tsx`; `frontend/src/lib/{dataset-api,experiment-api}.ts` | Implemented route families and browser API proxies exist. Dataset route accepts all verified roles and delegates controls to the component. Experiments route allows Owner/Admin/Viewer, with creation restricted to managers. |
| Rubrics and assignments | `frontend/src/app/t/[tenantId]/rubrics/[[...parts]]/page.tsx`, `assignments/[[...parts]]/page.tsx`; `app/api/v1/evaluations.py` | Rubric and assignment UI families exist. Backend supports draft/publish/version, eligible responses/reviewers, assignment progress, cancellation and constrained reassignment. Exact page states and visual quality still need browser audit. |
| Reviewer work | `frontend/src/app/t/[tenantId]/queue/page.tsx`, `evaluation/[itemId]/page.tsx`, `human-evaluations/history/page.tsx`; `app/api/v1/evaluations.py` | Queue, task detail, explicit server draft write, idempotent submission, and own history endpoints exist. Viewer is denied the queue/workspace. Owner/Admin can score only through a task assigned to their own user ID. |
| Runs/results | `app/api/v1/experiment_runs.py`, `app/tenancy/experiment_runs.py`; experiment frontend route/component | Run trigger returns 202. The backend rejects an active run and five-second cooldown with distinct 409 codes; the browser action disables a known active trigger and refreshes status after errors. History, result, combination and summary reads exist. Identity-bearing results require `READ_IDENTITY_RESULTS`, which Evaluator lacks. Runtime status, conflicts and failure recovery still need UI audit. |
| Styling/testing | `frontend/package.json`, `frontend/src/app/globals.css`, `frontend/e2e/shell.spec.ts` | Stack is Next 16, React 19, Tailwind 4, Radix Dialog, Lucide and Playwright. One narrow-viewport shell test exists. No axe-core dependency or automated WCAG audit was identified. |

## Permission and journey implications

`app/tenancy/permissions.py` is the authority: Owner has every predefined permission; Admin can manage experiments, rubrics, assignments and memberships; Evaluator can perform assigned evaluations but cannot read identity-bearing results; Viewer can read experiments and identity-bearing results but cannot manage or evaluate. Tenant is the isolation boundary, not a role. `app/api/v1/evaluations.py` enforces ownership of reviewer tasks and a single reviewer per assignment. UI labels must follow these rules. The Viewer Assignments sidebar entry is a confirmed mismatch.

The proposed Owner/Admin flow should be a resumable sequence across existing dataset, provider, experiment, run, rubric and assignment resources. Execution is asynchronous; a single blocking wizard would misrepresent it. The Evaluator flow can use existing queue, task, draft, submission and history contracts. The Viewer flow needs a real dashboard or a clearly chosen results entry point. Initial workspace creation and provider setup should be evaluated separately from repeat experiment creation.

## Priority findings for P4-01

| ID | Severity | Finding | Evidence | Next assessment action |
| --- | --- | --- | --- | --- |
| UX-01 | P0 | Dashboard, the expected workspace landing page, is a placeholder. | Navigation and catch-all section page | Define role-specific first action and empty/prerequisite states; validate in browser. |
| UX-02 | P1 | Settings is advertised but is a placeholder; provider/member administration has backend capability without a confirmed browser settings journey. | Navigation, catch-all page, provider/membership routes | Inventory what is exposed in browser and define supported administration entry points. |
| UX-03 | P1 | Viewer sees Assignments navigation and then receives denial; evaluation overview/history also expose queue/history links that lead to unavailable routes. | [Isolated role browser QA](runtime-role-qa.md), navigation and evaluation components | Align link visibility and fallback headings with route and backend authorization. |
| UX-04 | P0 assessment gate | Critical flows lack documented automated axe coverage and manual keyboard/screen-reader evidence. | Package manifest and `frontend/e2e/shell.spec.ts` | Test representative roles and 375/768/1440 px layouts; record actual failures before assigning fixes. |
| UX-05 | P1 | Cross-resource setup has no verified progress/resume journey. | Current route families and P4-01 target flow | Map server-owned resources, restart points, prerequisites, conflicts and recovery. |
| UX-06 | P1 | Vendor-published image references cover the target, but only ten of twenty images were visually inspected; image capture dates and current account-specific behavior remain unverified. | Competitive audit and screenshot index | Keep LangSmith/Braintrust observations tied to page text until images are accessible; retain version uncertainty for older Langfuse images. |
| UX-07 | P1 | Login has no password-recovery link; the existing Playwright shell test fails waiting for “Forgot password?”. | [Public browser QA](runtime-public-qa.md), auth form, `frontend/e2e/shell.spec.ts` | Confirm intended recovery policy and repair the route/test in a follow-on implementation issue. |
| UX-11 | P1 | White text on the dark-theme accent is 1.92:1 in shared and page-specific primary buttons. | [Color-token contrast check](accessibility-responsive-checklist.md), `frontend/src/app/globals.css`, `frontend/src/components/ui/button.tsx` | Specify an accessible dark-theme action foreground/fill pair and verify rendered button states. |
| UX-12 | P1 | Registration heading exceeds its card at 320 px with 200% root-font text enlargement, although the document has no horizontal scroll. | [Public browser QA and screenshot](runtime-public-qa.md), auth form | Specify wrapping/reflow at narrow enlarged-text sizes and retest with browser zoom. |
| UX-13 | P1 | Reviewer options in the Owner assignment form use UUID plus role rather than a human-readable name; the current reviewer API returns only those fields. | [Isolated Owner create-form capture](runtime-role-qa.md), assignment component and `app/api/v1/evaluations.py` | Specify a safe reviewer display-name contract and readable labels before implementation. |

## Assessment sequence

1. Capture every actual route and its loading, empty, error, success, disabled and narrow-screen states using role-specific test accounts. Include API calls and screenshots. Treat the catch-all route as a placeholder, not a feature.
2. Verify backend contract details for dataset import, provider configuration, run trigger, result viewing, rubric publication, assignment progress, draft revision, submission idempotency and browser session/CSRF. Existing EPIC 3 notes are leads, not proof of current behavior.
3. Gather dated, attributed public evidence for LangSmith, Langfuse, Braintrust and Arize Phoenix. Classify each observed flow; do not infer wizards from marketing language or invent screenshots.
4. Draft permission matrix and four journeys from verified contracts. Explicitly distinguish existing, proposed and future controls.
5. Specify tokens/components for the installed stack, responsive behavior, WCAG 2.2 AA checks, annotated desktop/mobile wireframes, and a dependency-aware gap backlog.
6. Record product/frontend/backend/QA review decisions and unresolved questions before calling P4-01 complete.

## Open questions requiring product or live-environment evidence

- Browser signup creates a tenant and Owner membership in source. What should users see if that commits but session creation fails?
- Are provider configuration and member management intended to be browser features in EPIC 4?
- Which synthetic fixture records should represent a completed run, published rubric, assignment and submitted evaluation for populated-flow QA? Empty-state role captures now exist in a disposable local database.
- What is the intended Viewer landing page, given the current Dashboard placeholder and Assignments mismatch?
- Is the blind-review promise limited to structured metadata when response text itself names a model or provider?

P4-01 remains open. Source-based drafts exist for the requested handoff artifacts; public home/auth and synthetic authenticated empty/prerequisite/denial pages have Chromium screenshots. Ten vendor images were visually inspected. Populated critical-flow screenshots, accessibility verification, remaining vendor visual review where accessible, and product/frontend/backend/QA review are still required before approval and closure.

## Acceptance status at this assessment

| P4-01 acceptance area | Evidence now | Status |
| --- | --- | --- |
| Four-product competitive review and screenshot target | Sourced comparison plus five vendor-published image references per product; ten images visually inspected, capture dates unverified | Partial |
| All routes, roles, states and API dependencies | Source inventory and contract matrix; 28 authenticated synthetic-role captures and settled empty-state API reads; populated detail, mutation, error and cross-tenant flows still missing | Partial |
| Four role journeys and design system | Draft journey maps, component/foundation spec and state map | Draft, review pending |
| WCAG 2.2 AA and responsive baseline | Checklist, token contrast measurements and enlarged-text public auth captures with two concrete design issues, initial keyboard/error association checks; no axe, screen-reader, browser-zoom or critical-role manual results | Partial |
| Annotated desktop/mobile wireframes | Text wireframes, 21-state static click-through prototype and 15 rendered exports including Owner first use; stakeholder review and broader state coverage pending | Partial |
| EPIC 3 gap revalidation | Current source checked; isolated seeded role empty/prerequisite/denial states captured, populated and deployed behavior untested | Partial |
| Prioritized follow-on issues | Provisional gap register with dependencies and sizes | Draft, review pending |
| Product, frontend, backend and QA approval | No review recorded | Missing |
