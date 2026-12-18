# P3-01 low-fidelity wireframes and journey handoff

Companion to [the experience design contract](p3-01-experience-design.md). These are layout and behavior specifications, not final visual designs. The conceptual image supplied with the issue informs hierarchy only. All controls labeled *mock* must display “Prototype: changes are not saved to the server” until integrated.

## Legend and shared shell

`[Action]` is a button, `(field)` is an input, `{state}` is a status, and `→` is navigation. The active tenant and role are always visible. The header contains the tenant switcher and account menu. The sidebar contains Dashboard, My Evaluation Queue and History when permitted, Rubrics and Assignments when permitted, Datasets, Experiments, Runs, and Settings. Results are reached through a run. Workspace is reached through an assignment. At narrow widths, a menu button opens the same hierarchy in a labeled drawer; opening it moves focus inside, and closing returns focus to the menu button.

```text
┌──────────────────────────────────────────────────────────────────┐
│ EvalForge        Tenant: Acme ▾                         Account ▾ │
├────────────────┬─────────────────────────────────────────────────┤
│ Dashboard      │ Breadcrumbs                                     │
│ My Queue       │ Page title                         [Primary]    │
│ History        │ Context / status / errors                       │
│ Rubrics        │                                                 │
│ Assignments    │ Page content                                    │
│ Datasets       │                                                 │
│ Experiments    │                                                 │
│ Runs           │                                                 │
│ Settings       │                                                 │
└────────────────┴─────────────────────────────────────────────────┘
```

On tenant switch, discard tenant-scoped cached views, close any open assignment, and load the new tenant landing page. Unsaved edits require a stay-or-leave dialog. A missing or suspended membership shows an access state without displaying the previous tenant's content. The shell never infers authorization solely from a hidden menu item.

## Journey map

| Journey | Entry → steps → outcome | Edge and permission behavior |
| --- | --- | --- |
| Authentication | Login/Register → credentials → tenant selection → role landing page | Existing public registration creates an active identity; onboarding policy remains a gate. Invalid login is generic; expired session preserves only a safe relative return path. Recovery is mock until an API exists. |
| Tenant onboarding | No workspace → choose existing membership or create tenant → dashboard/queue | Only active membership enters a tenant. Tenant creation currently exists for any authenticated user; product policy may change. Tenant switch resets scoped context. |
| Dataset management | Datasets → create/import → inspect items → edit/archive | Owner/Admin write; all four roles can read. Import errors show row numbers and counts. Archived dataset remains readable. |
| Provider setup | Settings → provider configurations → create/edit → save | Owner/Admin only. Secret value never reappears after save; validation and failed save retain safe non-secret edits. |
| Experiment creation | Experiments → create → choose dataset/configurations → activate → detail | Owner/Admin write; all roles read. Draft, active, archived labels follow backend values. Run launch is available only for eligible experiment state. |
| Execution | Experiment detail → start run → Run detail → monitor | Owner/Admin start; all roles read. Pending/running/completed/failed/cancelled status follows backend. Polling pauses when view is hidden; manual Refresh remains. |
| Results | Runs → Run detail → Results → response detail | All roles may read existing run results. Pending/running/failed/completed response states remain distinct. Response details in this manager-oriented context must never be reused as blind review data. |
| Human evaluation | My Queue → assignment → score → save/resume → review/submit → History | Owner/Admin/Evaluator perform evaluations per existing permission. Evaluation APIs do not yet exist. Only own draft/submission is visible; viewer has no queue. |
| Administration | Settings → members/tenant → change role or status → confirm | Owner/Admin manage non-owner memberships; only Owner can change owner memberships and lifecycle. Direct forbidden URL shows access denied. |

## Authentication and tenant selection

```text
Login                                  Register
EvalForge                              EvalForge
Email (____________)                   Email (____________)
Password (_________) [show]            Password (_________) [show]
[Sign in]                              [Create account] *policy pending*
Forgot password? *API gap*             Already have an account? Sign in
Error summary / field errors          Error summary / field errors

Choose workspace
Your workspaces: [Acme — Evaluator → Open] [North — Admin → Open]
[Create workspace] *policy pending*    No workspace? guidance
```

Login validates required email and password before submit, disables only the active submit while loading, and preserves email on error. Register uses the current endpoint only if the approved policy keeps public registration. Forgot and Reset screens show email / token and new-password fields in the prototype, with neutral success text and an explicit simulated-state label. Tenant selection lists only active visible memberships; suspended tenants are explained without exposing their data. Mobile uses a single column and full-width primary action.

## Dashboard, datasets, and provider setup

```text
Dashboard                           Datasets → Dataset detail
Tenant: Acme                        Search (____)  Status (___) [Create]
My work: 4 open → Queue             Name       Items  Status  Updated
Runs: 2 active → Runs               [Dataset row → Items / Import]
Recent runs                         Dataset / Name
Run name  Status  Progress          Items table: ordinal, prompt preview
                                     [Import] [Add item] [Archive]

Settings → Provider configurations
Provider   Configuration   Model   Status    [Configure]
Edit: Name (___)  Model (___)  Parameters (...)  Secret (••••)
[Save] [Cancel]  Secret is replaced only when a new value is entered
```

Dashboard counts are mock until an endpoint or client aggregation strategy is approved; no rankings or score analytics appear. Dataset list/read is available to all tenant roles; create, import, edit, archive are Owner/Admin actions. Import shows total/imported/invalid counts and a downloadable or inspectable row-error list. Provider configuration is visible only to Owner/Admin because its current API requires experiment management permission. Empty lists offer a role-appropriate next step; errors retain filters. On mobile, rows become labeled cards or a horizontally scrollable table with name/status/action always available.

## Experiments, runs, and results

```text
Experiments → Create
Name (________)  Dataset (select)
Provider configurations [multi-select]
Status: Draft   [Save draft] [Cancel]

Experiment detail
Name / Draft | Active | Archived
Dataset: name   Models: configuration list
[Edit] [Start run]   Recent runs → Run detail

Runs → Run detail
Run name / Status / Started / Updated
Completed 18 / Total 24  Failed 2
[Refresh]  Results: Status filter (___)
Result rows: Response label, Status, Preview, [Inspect]

Run → Result detail
Response status / Prompt / Optional context / Response text
Tokens / latency / finish reason where available
Failed response: reason and no score action
```

The experiment form uses actual backend `draft`, `active`, and `archived` states. Run detail uses `pending`, `running`, `completed`, `failed`, and `cancelled`. Individual responses use `pending`, `running`, `completed`, and `failed`; a completed response with empty text is visibly empty and cannot be selected for evaluation. Result inspection is nested under its parent run. Backend result IDs and metadata are allowed in this operational context under existing read permissions, but this screen is not the blind evaluator workspace. Mobile creation is a single-column sequence; run metrics wrap, and result cards preserve status and Inspect action.

## My Evaluation Queue and Evaluation Workspace

```text
My Evaluation Queue
Assigned to me  Open 4  Drafts 2  Submitted 8
Filter: Status (___)  Rubric (___)  Search (___)
Assignment    Rubric version   Status       Action
Response A    Quality v2       Not started  [Open]
Response B    Quality v2       Draft        [Resume]
Empty state: No assigned evaluations / Clear filters

Evaluation Workspace — desktop
Queue > Assignment 3 of 12   [Previous] [Next]   Saved 14:32
Prompt / Context / Response A  |  Rubric: Quality v2 / Guidance
Scrollable response text       |  Criterion: Accuracy (required)
                               |  ( ) 1  ( ) 2  ( ) 3  ( ) 4  ( ) 5
                               |  ( ) Not applicable  ( ) Unable to verify
                               |  Rationale (________________)
                               |  More criteria / Overall feedback
[Back to queue]                     [Save draft] [Review submission]

Evaluation Workspace — mobile
Queue > Assignment 3 of 12
Response A / Draft saved 14:32
Prompt → Context (if present) → Response
Rubric guidance → Score choices → Rationale → Feedback
[Previous] [Next]
[Save draft] [Review submission]
```

Queue has loading, no assignments, filtered empty, cancelled, unauthorized, and error states. Task counts are operational only. The workspace shows the server-assigned rubric version and a stable blind label. A blind payload must omit provider/model identity, response IDs, model-specific metadata, and identity-bearing metadata. Next/Previous follows server-provided assignment order. On unsaved navigation, prompt Save, Stay, or Discard; failure keeps local edits in view. A scored criterion has exactly one numeric or permitted exceptional selection. N/A and Unable to Verify are never treated as zero. Review submission shows each criterion, missing required choices/rationales, and feedback before confirmation. A completed task is read-only and links to own History. Draft-save conflict stops silent overwrite and offers reload/copy-local-work options; retry never duplicates a final judgment. These are UI contracts pending P3-10 API design.

## Rubrics, assignments, history, and membership

```text
Rubrics: Name / Draft or Published / Version / Updated  [Create]
Editor: Name, description, criterion name/scale/weight/guidance
        Allowed N/A / Unable, required rationale  [Preview] [Publish]
Assignments: Run → eligible responses → rubric version → reviewers → mode
             [Create assignments]   Status counts / [Cancel] [Reassign]
History: My submissions → submitted detail with response and rubric version
Members: Email / Role / Status  [Invite or add] [Edit role] [Suspend]
```

Rubric and assignment screens are mock for P3-05/P3-06; management permission, scoring policy, and cancellation rules remain P3-10 decisions. Published versions are presented as immutable. Assignment selection identifies failed or empty responses as ineligible. History contains only the current reviewer's submitted records. Member controls follow the existing role matrix: Admin cannot modify owner membership; owner changes require Owner. Every consequential action has a named-object confirmation. Mobile uses a stepwise assignment form and cards for history/members.

## State and accessibility checks

Every page has a loading skeleton, empty state, recoverable request error with Retry, and permission-denied state. Forms have an error summary, field-specific messages, and saved/unsaved status. Expired session returns to Login without rendering stale tenant data. Destructive actions use confirmation; success uses a status announcement. No status relies on color alone.

At 320 px width and 200% zoom, primary actions and scoring choices remain usable without horizontal page scrolling. Data tables may scroll within a labeled region or become cards. Dialogs trap focus while open and restore it on close. All controls have visible labels, visible focus, and keyboard operation. Score groups use fieldset/legend or an equivalent accessible group; save messages use a polite live region and blocking errors receive focus. Check text contrast and non-text control contrast against WCAG 2.2 AA, then test the workspace with keyboard and screen reader before finalizing component styling.

## Handoff gates

P3-02 implements the shell, routes, and mock fixtures from this contract. P3-03 through P3-08 implement the named screens and interactions. P3-09 validates blind review, accessibility, and responsive behavior with users. P3-10 maps approved screens to actual APIs and resolves onboarding, scoring, assignment, and RBAC gaps. No evaluation write is represented as persisted until integrated with a backend endpoint.
