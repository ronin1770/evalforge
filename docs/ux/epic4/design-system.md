# P4-01 design system specification — proposal

Status: draft for review, 2026-12-26. Current implementation uses React 19, Next 16, Tailwind 4, Radix Dialog and Lucide; existing global CSS has seven light/dark color variables, a 14 px panel radius, a focus outline and reduced-motion overrides. Values below are proposed tokens, not a claim that pages already use them. Build shared React primitives before migrating pages.

## Foundations

| Foundation | Proposed token/rule | Rationale and check |
| --- | --- | --- |
| Type | Arial/system sans; 14 px helper, 16 px body, 20/24/32 px headings; 400/600/700 weights; body line height 1.5, headings 1.25; long prose max 70ch; `font-variant-numeric: tabular-nums` for counts | Keep data readable at zoom and align status/progress figures. |
| Spacing | 4 px base; steps 4, 8, 12, 16, 24, 32, 48; form control min height 44 px; card gap 16 px | Consistent density and touch target starting point; validate 24 px minimum target/spacing under WCAG 2.2. |
| Layout | Desktop content max 1280 px, sidebar 240 px, header min 64 px; tablet 768–1023 px compact sidebar; mobile below 768 px menu dialog and single column. Main text forms max 760 px; wide data tables scroll within labeled regions. | Avoid whole-page horizontal scroll. Audit at 375/768/1440 CSS px and 200/400% zoom. |
| Color | Keep `--surface`, `--panel`, `--ink`, `--muted`, `--border`, `--accent`; add semantic `--focus`, `--danger`, `--warning`, `--success`, `--info` and subtle backgrounds in both themes. | Measure WCAG AA contrast before approving exact values. Never rely on hue alone for status. |
| Shape/layer | 8 px controls, 14 px panels, 1 px dividers; restrained shadow on dialogs/popovers only; defined overlay > header > content layers. | Avoid competing card elevation. |
| Icons | Lucide 16/20/24 px; text label for primary actions; icon-only controls need accessible names and tooltips. | Meaning cannot depend on icon shape alone. |
| Interaction | Hover and active cues plus global 3 px `:focus-visible`; pending action shows label and disables duplicate submission; destructive action needs confirmation. Preserve typed data on recoverable errors. | All journeys keyboard accessible; only server response marks completion. |

Theme preference currently lives only in shell state, so persistence across navigation/reload must be decided before promising it. Both themes need the same information hierarchy and semantic statuses.

## Shared components

Each component must expose disabled, pending, error, success and read-only variants where meaningful; put labels next to controls, preserve logical DOM order, and test both themes. The table gives anatomy, semantics, keyboard and responsive behavior for implementation.

| Component | Anatomy and variants | Semantics / keyboard / responsive rule | Sample use |
| --- | --- | --- | --- |
| Shell, role nav, tenant switch | Header with tenant name/role, primary nav, current item, mobile menu; switcher only for verified multi-membership session | `nav` label, `aria-current=page`, skip link, focus return from menu; collapse to dialog below 768 px | Viewer sees Experiments, no Assignments link. |
| Breadcrumbs and page header | Ancestors, h1, status, primary/secondary actions | Ordered list/nav label; action text remains visible on mobile | Experiment → Run 12 → Results. |
| Stepper and wizard footer | Labeled stage list with current/completed/blocked; Back, Save/Continue, Exit | Ordered list and `aria-current=step`; keyboard links to saved stages; vertical on mobile; never imply server save before response | Dataset → Models → Experiment. |
| Card and table | Title, metadata, status, actions; table caption, headers, filter toolbar, pagination | Whole-card link only when one primary action; tables use proper headers and labeled scroll region; cards on narrow screens | Datasets and run combinations. |
| Filter and searchable selector | Label, query, selected count, clear, results and empty state | Native input/select first; combobox only with full arrow/Enter/Escape behavior; filters remain visible at mobile width | Reviewer and dataset selection. |
| Form field, textarea, multi-select | Label, required hint, control, helper, error | `htmlFor`, `aria-describedby`, `aria-invalid`; no color-only error; stacked on mobile | Dataset import mapping, experiment name. |
| Badge and progress | Text state, optional icon, numeric completed/total, last update | `role=status` for changes; avoid frequent polling announcements; compact text wraps | Run: 18 of 24 complete. |
| Dialog and confirmation | Title, description, consequence, cancel/confirm | Radix Dialog focus trap, Escape, focus return; no long-running process trapped inside | Submit scoring. |
| Toast/inline alert and validation summary | Concise outcome, action/retry, linked fields | Live region appropriate to urgency; focus summary after failed submit; persist until acknowledged for critical errors | Import rejected: 3 row errors. |
| Skeleton and empty state | Stable region matching content; explanatory text and allowed next action | Skeleton hidden from assistive tech, region status announced once; no inaccessible dummy buttons | No published rubric. |
| Rubric criterion editor | Criterion name, scale/type, weight, guidance, required, reorder/delete | Fieldset/legend per criterion; keyboard reorder buttons; total-weight validation and revision conflict | Draft rubric. |
| Response viewer | Neutral response label, prompt/context/response, copy/expand where safe | Headings, pre-wrap text, no structured model identity for reviewers; single column on mobile | Assigned task. |
| Score control | Criterion legend, choices, rationale, unavailable option if contract allows | Radio group or native select; required state and error associated; full keyboard operation | Numeric/pass-fail/labeled score. |
| Draft-save status | Unsaved/saving/saved at time/conflict | Polite announcement; explicit Save draft action; no fake autosave claim | Evaluator task. |
| Run status and read-only submission detail | Stage text, counts, errors, refresh; final rubric version, scores, time | Poll updates without focus jumps; immutable detail has no editable controls | Run inspection and own history. |

## State pattern

For each screen, design: initial loading, empty, permission denied, network error with retry, partial result, conflict/stale data, pending mutation, success and read-only terminal state. Show server timestamp/resource ID in a secondary position when it aids support, but use names and neutral labels as the primary identifier. A blocked stage explains the prerequisite and offers a permitted route to resolve it.
