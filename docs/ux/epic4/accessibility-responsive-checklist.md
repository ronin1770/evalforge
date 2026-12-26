# P4-01 accessibility and responsive acceptance checklist

Target: WCAG 2.2 AA. This is a test plan, not a conformance statement. `frontend/src/app/globals.css` already defines light/dark variables, a global focus outline, skip link styling and reduced-motion overrides. `frontend/e2e/shell.spec.ts` covers one narrow navigation case. Axe coverage and manual results are still missing.

| Area | Required evidence | Current status |
| --- | --- | --- |
| Keyboard journeys | Complete Owner/Admin setup, evaluator draft/submit, and Viewer inspection without mouse. Check tab order, step navigation, menu/dialog open/close and focus return. | Untested in browser. |
| Form semantics | Every dataset, experiment, rubric, assignment and scoring field has visible label; required/error messages use `aria-describedby` and `aria-invalid`; score choices grouped by criterion. | Source review and browser audit pending. |
| Live updates | Announce run status changes, import validation, draft save, submission success/conflict and network retry with appropriate `role=status` or alert, without repeated noisy announcements. | Some components use status/alert; end-to-end announcement unverified. |
| Contrast and status | Measure text, icon, focus and control contrast in both themes; supplement color with text/icons for run and assignment status. | Global CSS token pairs measured below. A dark-theme primary-button text failure is confirmed in source; other page-specific pairs remain untested. |
| Reflow and target size | Check at 375, 768, 1440 CSS px, 200% and 400% zoom. No horizontal page scroll for critical actions, clipped dialogs, obscured focus or undersized touch targets. | Public auth pages checked at 320/375/768 px with normal and 200% root-font text enlargement. Registration heading overflows its card at 320 px enlarged text (UX-12). [Synthetic role empty-state captures](runtime-role-qa.md) at 375/768/1440 px showed no whole-document overflow. Real browser zoom, touch targets and populated journeys remain untested. |
| Dialogs | Accessible name/description, focus trap while open, Escape/Cancel, focus return and no forced modal wait during asynchronous runs. | Radix Dialog used in shell; submission confirmation design pending. |
| Motion | Honor reduced-motion preference for any added transitions or progress animation. | Global CSS present; new components must comply. |
| Automated tests | Add Playwright + `@axe-core/playwright` checks for public auth, each role’s landing page, dataset/experiment, rubric/assignment, queue/workspace and history in both themes and representative widths. | Axe package absent; tests not run. |
| Manual review | Record keyboard walkthrough and at least one screen-reader pass for critical journeys, with browser/OS/version, role, viewport and issue IDs. | Disposable role accounts now exist for local QA; populated task fixtures, a screen-reader pass and target-environment review remain pending. |

Every issue needs a route, role, viewport, reproduction steps, expected/actual behavior, screenshot or recording reference, severity and fix owner. Automated success alone does not establish WCAG conformance.

## Global color-token contrast check

Calculated from `frontend/src/app/globals.css` on 2026-12-26 with the WCAG relative-luminance formula. [WCAG 2.2 text contrast](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum) requires 4.5:1 for ordinary text, with a 3:1 exception for large text; [non-text contrast](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast) requires 3:1 where the visual boundary or state indicator is needed to identify a component. These are token-pair checks, not a rendered-page conformance audit.

| Foreground / background | Light | Dark | Finding |
| --- | ---: | ---: | --- |
| `--ink` / `--surface` | 14.84:1 | 16.72:1 | Meets ordinary-text threshold. |
| `--ink` / `--panel` | 15.76:1 | 14.71:1 | Meets ordinary-text threshold. |
| `--muted` / `--panel` | 6.18:1 | 8.46:1 | Meets ordinary-text threshold. |
| `--accent` / `--panel` | 5.85:1 | 8.22:1 | Meets ordinary-text threshold for links where this pair is used. |
| White text / `--accent` | 5.85:1 | **1.92:1** | Dark theme fails ordinary and large-text thresholds. The shared `components/ui/button.tsx` and several page buttons use this pair. |
| `--border` / `--panel` | 1.33:1 | 1.55:1 | Below 3:1. Inspect individual controls: a border is not always required for recognition when text or an icon already identifies the control. |
| `--border` / `--surface` | 1.25:1 | 1.77:1 | Below 3:1. Inspect dividers and controls in rendered context before assigning a criterion failure. |

**Design correction for UX-11:** Use a dark foreground on the light dark-theme accent, or choose a darker dark-theme action fill that keeps white text at 4.5:1 or more. `--surface` on the current dark accent measures 9.34:1, but the selected pair must also be checked in actual button, disabled, hover and focus states. Keep decorative borders separate from any border needed to identify an input or state.
