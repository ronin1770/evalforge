# P4-01 annotated wireframe source — draft state map

Text wireframes below are low-fidelity proposals. `[E]` is an existing route/API capability, `[P]` is a proposed UI control, `[F]` is future/out of scope. Arrows are click-through transitions to implement in a prototype; they are not live links.

Open the [static click-through prototype](prototype.html) in a browser to follow the Owner/Admin, Evaluator and Viewer paths at desktop or mobile width. It uses anchor links, has no backend connection and never saves data. The text wireframes below remain the annotated source for critical layouts.

The prototype contains 21 linked states/screens, including Owner first-use workspace selection, no-membership and post-signup sign-in recovery. In Chromium at 375 px, Start evaluation reaches the dataset state without horizontal document overflow. The exports below are visual proposals, not screenshots of implemented pages. Whole-document overflow checks at captured widths do not establish zoom or keyboard behavior.

| Flow | Desktop/tablet export | Mobile export |
| --- | --- | --- |
| Owner first use | [Workspace selection, 1440 px](exports/workspace-select-1440.png) | [No membership, 375 px](exports/no-membership-375.png); [signup recovery, 375 px](exports/signup-recovery-375.png) |
| Owner/Admin entry and dataset | [Dashboard, 1440 px](exports/owner-dashboard-1440.png) | [Dataset, 375 px](exports/dataset-375.png) |
| Experiment setup and run | [Run inspection, 1440 px](exports/run-1440.png) | [Experiment, 375 px](exports/experiment-375.png) |
| Assignment and administration | [Settings, 1440 px](exports/settings-1440.png) | [Assignment, 375 px](exports/assignment-375.png) |
| Evaluator queue and scoring | [Queue, 1440 px](exports/evaluator-queue-1440.png) | [Task, 375 px](exports/evaluator-task-375.png) |
| Submission and history | [Read-only history, 1440 px](exports/history-1440.png) | [Confirmation, 375 px](exports/submit-confirm-375.png) |
| Viewer read-only work | [Dashboard, 768 px](exports/viewer-768.png) | [Results, 375 px](exports/viewer-results-375.png) |

## Owner/Admin dashboard and setup, desktop 1440 px

```text
┌ Workspace / role [E] ─────────────────────────────── Help / theme [E] ┐
│ Dashboard [P]  Datasets [E]  Experiments [E]  Rubrics [E] ...          │
├────────────────────────────────────────────────────────────────────────┤
│ Start evaluation [P]       Recent runs [P]        Review progress [E] │
│ Prerequisites: Dataset ✓  Provider !  Rubric ✓ [P]                     │
│ [P] Dataset → Models → Experiment → Run → Rubric → Assignment → Review  │
│ [E] saved resource link on each completed stage; run status is durable │
└────────────────────────────────────────────────────────────────────────┘
```

Stage click-through: Dashboard → existing dataset list/new/detail/import → existing provider selector (configuration management absent) → existing experiment new/detail → existing run history/detail/results → existing rubric new/detail/publish → existing assignment new/detail → existing progress. A blocked prerequisite shows the missing resource and a permitted link. A running stage exits to dashboard and resumes via saved run link. `[F]` automatic reviewer distribution and automatic judge are absent.

## Owner/Admin setup, mobile 375 px

```text
┌ Menu [E]  Workspace / role [E] ┐
│ Start evaluation [P]           │
│ Step 3 of 7: Experiment [P]    │
│ Saved dataset: Support cases   │
│ Name [E]                       │
│ Description [E]                │
│ Models selected [E]            │
│ [Back]  [Save and continue]    │
│ Exit setup [P]                 │
└────────────────────────────────┘
```

No wide comparison table is forced into a narrow viewport; use stacked result cards or a labeled table scroll region. Keep the active step and status visible without relying on color.

## Evaluator queue and task, desktop 1440 px

```text
┌ My queue [E]  Pending | In progress | Submitted [E] ────────────────┐
│ Response 4 · Rubric v2 · Draft saved 10:42 [P status wording]       │
└──────────────────────────────────────────────────────────────────────┘
┌ Response 4 [E] ─────────────────┬ Rubric v2 [E] ─────────────────────┐
│ Prompt / context / response    │ Criterion 1 [score] [rationale]    │
│ Neutral label, no model fields │ Criterion 2 [score] [rationale]    │
│                                 │ Save draft [E]  Submit [E]          │
└─────────────────────────────────┴────────────────────────────────────┘
```

Task transitions: Queue → response inspection → criterion scoring → explicit draft save with status → submit opens `[P]` confirmation/validation summary → success with `[P]` next-task action → `[E]` immutable own history. A 412 conflict returns to a reconciliation state; a failed network request keeps entered values. Response text may reveal model identity even though structured fields are hidden.

## Evaluator mobile 375 px

```text
┌ Response 4 · Rubric v2 ────────┐
│ Response [E]                  │
│ Expand long text [P]          │
│ Criterion 1                  │
│ ( ) Score A  ( ) Score B      │
│ Rationale                    │
│ Save draft [E]  Submit [E]    │
└───────────────────────────────┘
```

Content stays in DOM reading order: response before scores, then actions. The confirmation dialog includes a title, consequences, Cancel and Confirm; submission success has a persistent page message.

## Viewer and administration states

Viewer desktop/mobile: `[P]` read-only dashboard card → `[E]` Experiments → `[E]` run detail/results; no creation, trigger, assignment or scoring controls. Empty state says no experiments available without offering a forbidden create action. Owner administration: `[P]` Settings → member/provider sections only after browser-safe contracts are confirmed; otherwise show an operator-managed prerequisite message. No tenant switcher appears unless the session has more than one verified membership.
