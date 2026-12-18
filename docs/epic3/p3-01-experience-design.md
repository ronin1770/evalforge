# P3-01 — Human evaluation experience design

Status: P3-01 design contract prepared for review. The agreed style is an approachable SaaS dashboard with developer-focused evaluation screens. The supplied [UI reference](p3-01-ui-ux-guidance.png) is conceptual guidance, not an approved final design. The annotated [wireframes and journeys](p3-01-wireframes.md) are the implementation handoff. This document does not approve onboarding policy or new APIs.

## Existing product constraints

- EPIC 1 has `owner`, `admin`, `evaluator`, and `viewer` tenant roles. Owners and admins manage experiments and memberships; evaluators can perform evaluations; viewers cannot. Evaluation management permissions still need a backend definition.
- `POST /api/v1/auth/register` currently creates an active user with email and password. `login`, `refresh`, `logout`, and `me` exist. There is no password recovery or email verification route in the current API.
- An authenticated user can create a tenant and becomes its owner. A registered identity does not automatically have access to another tenant.
- EPIC 2 stores an experiment run item snapshot with prompt and optional context. A model response has `pending`, `running`, `completed`, or `failed` status and nullable response text. The current results API includes model identifiers and provider metadata, so it must not feed a blind review screen directly.

## Role journeys

| Role | Entry | Main path | Exit or exception |
| --- | --- | --- | --- |
| Returning user | Login | Select an active tenant, then enter role-appropriate home | Expired session returns to login with an explanation and a safe return path |
| New user | Register prototype | Follow the approved account and tenant onboarding policy | Until policy is decided, prototype registration is labeled simulated |
| Evaluator | My Evaluation Queue | Find assigned work, filter by status, open an eligible item, and resume a draft | Empty queue, cancelled assignment, or lost permission has an explicit state |
| Evaluator | Evaluation Workspace | Read prompt/context/response, score the assigned rubric, save draft, move between assigned items, resume, confirm and submit | Failed or empty response is ineligible; stale draft or lost permission shows a recoverable state |
| Evaluator | Evaluation History | See only own submitted evaluations and the rubric version used | No access to peers' draft or feedback |
| Manager (owner/admin, pending permission decision) | Rubrics | Create/edit a draft, preview it, publish an immutable version | Published version cannot be edited in place |
| Manager | Assignments | Select run and eligible responses, rubric version, reviewers and mode; create and monitor assignments | Cancellation and reassignment require explicit confirmation and audit rules |
| Viewer | Dashboard | Read permitted operational pages | No scoring or management controls |
| Dataset manager (owner/admin) | Datasets | Create or import a dataset, inspect items, then select it for an experiment | Show import errors and archived state |
| Experiment manager (owner/admin) | Experiments and Runs | Configure an experiment, start a run, monitor progress, then inspect results within that run | Distinguish failed, partial, and completed responses |
| Tenant manager (owner/admin) | Settings | Configure providers and manage memberships under existing permissions | Mask credentials and confirm consequential actions |

## Information architecture

Public: Login, Register, Forgot Password, Reset Password. The latter three remain prototype states until account policy and supporting APIs are approved.

Within the selected tenant: Dashboard, My Evaluation Queue, Evaluation History, Rubrics, Assignments, Datasets, Experiments, Runs, Settings, and Profile. Evaluation Workspace is entered from an assigned queue item, rather than treated as an unscoped destination. Results and individual model responses live inside Run detail; a “Results” shortcut may lead to run-scoped results but must not imply a separate data hierarchy. The tenant switcher stays in the header. Queue and History appear only to roles allowed to evaluate; rubric and assignment editing appears only to authorized managers. Direct navigation to forbidden routes must show an access-denied page; backend authorization remains required.

The default landing page is My Evaluation Queue for an evaluator and Dashboard for a manager or viewer. Switching tenant clears open assignment context and reloads navigation and counts. Links to tasks use opaque assignment identifiers; blind screens never place response, model, or provider identifiers in the URL.

Canonical frontend route pattern (design proposal): `/t/[tenantId]/dashboard`, `/t/[tenantId]/queue`, `/t/[tenantId]/queue/[assignmentId]`, `/t/[tenantId]/history`, `/t/[tenantId]/rubrics`, `/t/[tenantId]/assignments`, `/t/[tenantId]/datasets`, `/t/[tenantId]/experiments`, `/t/[tenantId]/runs`, and `/t/[tenantId]/runs/[runId]/results/[resultId]`. Breadcrumbs follow this hierarchy; the workspace uses Queue → Assignment, while response inspection uses Runs → Run → Result. Route identifiers do not grant access. These frontend routes are independent of FastAPI paths.

## Role-to-action navigation contract

| Action | Owner | Admin | Evaluator | Viewer |
| --- | --- | --- | --- | --- |
| Read datasets, experiments, runs and results | Yes | Yes | Yes | Yes |
| Manage datasets, experiments and runs | Yes | Yes | No | No |
| Manage memberships and provider configuration | Yes | Yes, except owner memberships | No | No |
| Perform assigned evaluations | Yes | Yes | Yes | No |
| Manage rubrics and assignments | Proposed | Proposed | No | No |

The first four rows follow existing EPIC 1 role permissions and EPIC 2 route checks. The last row is a proposed UX rule pending P3-10 authorization design. No new role or permission is implied by this document. Navigation visibility mirrors permissions; direct URL access still receives a server-enforced denial.

## Evaluation Workspace wireframe

Desktop (minimum target width 1024 px):

```text
Tenant switcher / navigation                         Profile
Queue > Assignment 03 of 12          Previous / Next  Draft status
-----------------------------------------------------------
Prompt and context              | Rubric v2 instructions
Prompt text                     | Criterion 1 / required
Optional context or "None"      | Score / N/A / Unable to verify
                               | Guidance and rationale
Response                       | Criterion 2 ...
Response text                  | Overall feedback
-----------------------------------------------------------
Back to queue                   Save draft   Review submission
```

The workspace shows one response at a time. In blind mode, the response header uses a stable neutral label such as “Response A”; it never shows model/provider name, model parameters, provider IDs, latency, token counts, error metadata, or identity-bearing dataset metadata. The server chooses assignment order and neutral labels. In disclosed mode, identity can appear only where authorized and useful.

Each criterion has a labeled score control matching its published scale, with separate explicit choices for Not Applicable and Unable to Verify only when that criterion allows them. These choices are stored as distinct values, never numeric zero. Guidance is adjacent to the control; required rationale rules are explained before submit. The Review submission step lists missing fields and shows the response and rubric version being submitted. Final submission requires a clear confirm action. A submitted task becomes read-only and links to the reviewer's history.

Tablet: stack prompt/context and response above scoring, with a persistent action bar that does not cover content. Mobile: one column, collapsible rubric guidance, visible section headings and progress, with Save and Review actions at the bottom. Text remains selectable and scrollable; no horizontal scrolling for scoring.

Mobile wireframe (320 px minimum):

```text
Tenant / menu
Queue > Assignment 03 of 12
Response A                 Draft saved 14:32
[Prompt]
[Context, if present]
[Response]
[Rubric v2 instructions]
[Criterion 1: score choices / N/A / Unable]
[Criterion 1: rationale]
[Criterion 2 ...]
[Overall feedback]
Previous item        Next item
Save draft       Review submission
```

Previous/Next navigates only within the server-provided assigned queue order. If there are unsaved edits, the UI prompts to save or stay before navigation. The mobile action row remains reachable without covering the last field. The workspace is the design-system validation screen: score groups, guidance, statuses, dialogs, error summaries, and narrow-layout behavior must work here before the shell's visual conventions are finalized.

## Supporting low-fidelity wireframes

| Screen | Visible content and action | Empty, error, and mobile behavior |
| --- | --- | --- |
| Login/Register | Email/password fields; submit; recovery link; policy-dependent registration path | Inline validation; generic authentication error; one-column mobile form |
| Tenant selection | Active memberships, role, select tenant; create tenant where policy permits | No-membership guidance; inaccessible tenant state; stacked mobile cards |
| Dashboard | Tenant name, operational counts and recent runs; links to queue and runs | Unsupported counts marked as mock; no leaderboard; stacked mobile cards |
| My Evaluation Queue | Assignment label, rubric version, status, due date if available; filter; Open/Resume | Empty and filtered-empty states; compact mobile cards; no peer scores |
| Dataset list/detail/import | Dataset status, items and import feedback; create/import action for managers | Per-row import errors; mobile item cards or usable table scroll |
| Provider configuration | Provider and model setup with masked credential state | Permission denied and failed-save states; stacked form on mobile |
| Experiment list/create/detail | Dataset selection, models, draft/active/archived status, run launch | Validation and locked-edit states; stepwise mobile form |
| Run list/detail/results | Run status and counts; results nested under run; inspect response status, text, latency and tokens where authorized | Partial/failed run messaging; mobile result cards; no blind-workspace shortcut that leaks identity |
| Rubrics/Assignments | Draft rubric editing, publish preview, eligible response selection, reviewers and progress | Ineligible responses show reason; mobile stepwise form |
| Membership settings | Members, roles and statuses; authorized edits | Confirmation and permission-denied states; mobile cards |

All supporting wireframes are structural specifications; visual mockups remain a P3-01 review artifact. Manager result inspection and evaluator blind review are separate contexts with separate data contracts.

## Design tokens and component contract

Use a light default theme, neutral surfaces, one restrained accent, and semantic success/warning/error colors with text labels. Use a system sans-serif stack, a 4 px spacing unit, and consistent heading levels. Proposed layout breakpoints are narrow under 640 px, medium 640–1023 px, and wide 1024 px and above; validate at 320 px and 200% zoom. Dark mode is optional and cannot block the first prototype.

Reusable components: button, link, labeled field, select, radio group, checkbox, text area, badge, tooltip, card, breadcrumb, tenant selector, side navigation, page header, table, empty state, skeleton, status banner, confirmation dialog, and toast. Forms show errors beside fields and in a focusable summary. Tables retain critical row identity and actions on narrow screens. Confirmation dialogs state the affected object and action. Unsaved changes trigger a leave warning. Timestamps use one locale-aware format and include a full value on demand.

Next.js, TypeScript, Tailwind CSS, and accessible reusable components are an implementation recommendation for P3-02, not a P3-01 requirement.

## Existing API mapping and gaps

| Experience | Existing API / model | Gap for later issue |
| --- | --- | --- |
| Login and account | `/api/v1/auth/register`, `login`, `refresh`, `logout`, `me` | Recovery, verification, activation, and approved registration policy (P3-03/P3-10/P3-14) |
| Tenant selection and settings | `/api/v1/tenants`, memberships | Onboarding policy and a frontend-safe current-membership presentation to assess in P3-10 |
| Datasets and items | Tenant dataset, item, import/export routes | Dashboard summaries and frontend pagination/filter behavior to assess in P3-10 |
| Provider configurations | Tenant provider-configuration routes | Secret replacement UX must follow existing write contract |
| Experiments and runs | Tenant experiment and run routes | Dashboard operational summary may require aggregation |
| Run-scoped results | `/api/v1/tenants/{tenant_id}/experiments/{experiment_id}/runs/{run_id}/results` | Existing result payload is unsuitable for blind evaluator delivery |
| Queue, rubric, assignment, draft, submit, history | No EPIC 3 routes yet | New contracts after UI approval (P3-10–P3-13) |

The mapping is an inventory for frontend design, not permission to implement new APIs in P3-01.

## Scoring contract gaps for P3-10

The frontend needs an assignment identifier, stable blind label/order, prompt, optional context, eligible response text, published rubric version and criterion definitions, allowed score values and exceptions, required rationale rules, current draft and revision, and submission state. It needs save draft, conflict detection, final submit, and own-history actions. EPIC 1/2 do not currently supply these evaluation contracts. Mock flows must label persistence as simulated and must not infer scoring weights, draft storage, or submission semantics from the existing results API.

## Component and state conventions

- Shared shell: header, tenant switcher, role-aware side navigation, page title, status banner, and an accessible main landmark.
- Shared primitives: labeled text field, radio group, select, textarea, button, confirmation dialog, toast/status message, empty state, error panel, and skeleton. Use one primary action per region and plain action labels.
- Draft status: Unsaved changes → Saving → Saved at time; save failure keeps edits in view with Retry. A stale draft shows a conflict panel with server and local timestamps and prevents silent overwrite. Submission failure keeps the draft and permits retry. Duplicate submission returns the submitted read-only view.
- Queue states: loading, no assignments, filtered empty, ready, in progress, submitted, cancelled, unauthorized. Show progress as task counts, not benchmark analytics.
- Failed or empty EPIC 2 responses appear in manager selection as ineligible with a reason. They never appear as scoreable evaluator tasks.
- Mock fixtures must cover two tenants, at least two reviewers, two rubric versions, missing context, a failed response, partial draft, blind and disclosed tasks, stale draft, and all save/submit states. Every simulated write displays “Prototype: changes are not saved to the server.”

## Accessibility acceptance targets

- Full workflow is usable with keyboard only; focus follows visual order and returns to the invoking control after a dialog closes.
- Every score and exceptional choice has a programmatic criterion label. Validation references the affected field and is announced with an error summary on submission.
- Save/submit status uses a polite live region; destructive or blocking errors receive focus. Color is never the sole status signal.
- At 200% zoom and a 320 px viewport, controls remain usable without horizontal page scrolling. Text contrast meets WCAG 2.2 AA; interactive controls have visible focus and adequate hit areas.
- Screen reader review includes blind-mode identity checks and differentiation between Not Applicable and Unable to Verify.

## Product decisions before API work

1. Choose invitation-only or self-service account/organization creation. The existing API currently allows public active registration and authenticated tenant creation; decide whether to retain or restrict those behaviors.
2. Decide email verification, activation, tenant membership acceptance, password reset expiry, rate limits, and enumeration-safe responses. The prototype may display these paths but cannot imply they are available now.
3. Define who may manage rubrics and assignments, whether owners/admins may also review, and how reassignment affects a draft or submitted judgment.
4. Approve criterion scales, weight meaning, required rationale, and exception rules. EPIC 3 stores judgments; it does not calculate benchmark rankings.
5. Approve the central Evaluation Workspace mock journey before new backend contracts. Validate one blind task, one resumed draft, one validation failure, and one successful submission on desktop and mobile.

## P3-01 review checklist

- [ ] Evaluator and manager journeys accepted.
- [ ] Dataset, provider, experiment, run, results, and tenant journeys accepted.
- [ ] Workspace wireframe and responsive behavior accepted.
- [ ] Queue and workspace desktop/mobile wireframes reviewed, including item navigation and save states.
- [ ] Navigation and permission visibility accepted.
- [ ] Results are inspected within their parent run; actual roles match Owner/Admin/Evaluator/Viewer.
- [ ] Accessibility and mock state coverage accepted.
- [ ] Onboarding policy recorded as a decision for P3-03/P3-10.

P3-02 may proceed with clearly labeled simulated workflows while these decisions are reviewed. P3-10 and later backend work require the approved frontend journeys and account policy.
