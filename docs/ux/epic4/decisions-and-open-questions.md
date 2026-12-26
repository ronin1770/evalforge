# P4-01 decisions and open questions

Reviewed 2026-12-26. These are draft design recommendations. No product, frontend, backend or QA stakeholder sign-off has occurred.

| ID | Proposed decision / question | Current evidence | Owner needed |
| --- | --- | --- | --- |
| D1 | Use a resumable resource-backed setup stepper, followed by separate asynchronous run and reviewer workspaces. | Existing dataset/experiment/run/rubric/assignment APIs; vendor workspaces in competitive audit. | Product + FE + BE |
| D2 | Owner/Admin can score only when individually assigned; Viewer has no assignment or queue navigation. | Backend permission and `own_task`; current Viewer sidebar mismatch. | FE + QA |
| D3 | Blind review promises only structured identity masking, with a visible warning that response text may name a model/provider. | Evaluation projection and existing queue text. | Product + security + QA |
| Q1 | What is the recovery when browser signup creates the account and tenant but session creation fails? | `web_auth.py` returns `authenticated:false`; auth form redirects to sign-in with a notice. Runtime test pending. | Product + BE + QA |
| Q2 | Should EPIC 4 provide browser member and provider configuration, or display operator-managed instructions? | Backend routes exist; Settings is placeholder and no management page was found. | Product + BE + FE |
| Q3 | How should user-facing resume state be stored without server-side wizard drafts? | Existing resources are durable; unsaved step inputs are not. | Product + FE |
| Q4 | What is the Viewer landing page and which aggregate evaluation progress is permissible? | Dashboard placeholder; Viewer can inspect experiments/results but cannot evaluate. | Product + BE |
| Q5 | How should the guided setup present an already-active run, cooldown, and partial failure? | Source returns 409 `experiment_run_active` or `experiment_run_too_soon` (five seconds); existing trigger UI has messages and status refresh. Seeded browser behavior and partial-failure wording remain untested. | Product + FE + QA |
| Q6 | Are submitted evaluation detail and rubric version exposed in the intended history route, and should own history be discoverable directly from queue? | Backend history endpoints and UI history cards exist; browser confirmation pending. | Product + FE |
| Q7 | Which synthetic populated records and approved target environment should complete role UX and accessibility review? | [Isolated synthetic-role captures](runtime-role-qa.md) now cover empty/prerequisite/denial pages without touching the configured development DB. Run, assignment, submission and screen-reader paths remain untested. | Product + QA |

Review log: pending. Record date, participants, decision, evidence and follow-up issue here after review. P4-01 cannot be signed off from this draft alone.
