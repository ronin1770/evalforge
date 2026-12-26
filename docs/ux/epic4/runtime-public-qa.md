# P4-01 public-route browser QA

Captured 2026-12-26 against the local Next 16 development server using Playwright Chromium. Screenshots used `127.0.0.1:3000`; interaction checks used the server's `localhost:3000` origin so client hydration worked. The local backend health endpoint returned 200; no authenticated account or production data was used. These results cover public routes only and do not establish WCAG conformance.

| Route / state | Viewport | Evidence | Observation |
| --- | --- | --- | --- |
| `/` initial | 375 × 812 | [Public home screenshot](screenshots/public-home-375.png) | Sign-in and account-creation links visible. Development build also displays the evaluation demo link. |
| `/login` initial | 375 × 812 | [Mobile login screenshot](screenshots/login-375.png) | Form fits one column; email/password, show-password, sign-in and create-account controls visible. No password-recovery link. |
| `/login` initial | 768 × 900 | [Tablet login screenshot](screenshots/login-768.png) | Centered form; no password-recovery link. |
| `/register` initial | 375 × 812 | [Mobile registration screenshot](screenshots/register-375.png) | Full name, workspace name, email, password, confirmation and submit visible in one column. |
| `/register` initial | 1440 × 900 | [Desktop registration screenshot](screenshots/register-1440.png) | Centered form, same fields. |
| `/t/arbitrary/dashboard` without session | default Chromium viewport | Browser navigation to this path, waited for hydration | Final path `/login`; Sign in heading visible. A raw curl request received 200 with client-side redirect behavior, so browser outcome is the meaningful check. |

Document `scrollWidth` equaled `clientWidth` for `/login` and `/register` at 375, 768 and 1440 CSS px. This only rules out whole-document horizontal overflow in the captured initial state; it does not test zoom, keyboard completion, focus visibility, error states or touch targets.

Additional Chromium reflow check at 320, 375 and 768 CSS px used the normal root font size and a scripted `document.documentElement.style.fontSize = '200%'` text-enlargement condition. Both public auth pages had document `scrollWidth === clientWidth`, and input/button/link rectangles stayed within the viewport in all 12 combinations. This simulates enlarged root-relative text, **not** browser zoom or a full WCAG resize/reflow test. At 320 px with enlarged text, the [login capture](screenshots/login-320-text200.png) remains within its card, while the [registration capture](screenshots/register-320-text200.png) shows the “Create an account” heading extending past the card border. Its heading box is 158 px wide but has 230 px of scrollable text content; this is a visible component-level overflow despite the page-level check passing. Record as UX-12 and retest at real browser zoom and other text settings before closure.

On the hydrated localhost login page at 375 px, seven Tab presses visited Skip to content → EvalForge → Email address → Password → Show password → Sign in → Create account. Submitting the empty form displayed both field errors and set `aria-invalid=true` on email and password. This verifies only the initial focus sequence and empty-form client validation; no screen reader, full keyboard journey or API error path was tested. The show-password button changed to Hide password on localhost. It did not respond when testing the `127.0.0.1` origin because the dev HMR WebSocket failed there, so no interaction conclusion is drawn from that origin.

Existing command: `pnpm exec playwright test e2e/shell.spec.ts --reporter=line` from `frontend/`. Result: **1 passed, 1 failed**. The narrow 320 px public-home overflow check passed. The auth/protected-workspace test timed out after 30 seconds waiting for the absent `Forgot password?` link at `frontend/e2e/shell.spec.ts:10`; subsequent protected-route assertions were not reached. The page snapshot showed the sign-in form and Create account link, matching the screenshots above. This is a test/product mismatch requiring a recovery-policy decision and follow-on implementation, not evidence that the protected route fails.

No axe scan or manual screen-reader review was performed in this public-route pass. Later isolated synthetic-role captures are documented separately in [runtime-role-qa.md](runtime-role-qa.md).

The configured `TENANT_TEST_*` database URLs have the same database name as the development URL, and the configured runtime/migrator roles lack database-creation privilege. No audit accounts or tenant data were inserted into that shared local database. A separate temporary PostgreSQL cluster was later provisioned for [synthetic authenticated role captures](runtime-role-qa.md).

Read-only unauthenticated requests to the local backend returned HTTP 401 for `GET /api/v1/auth/web/me/tenants`, `GET /api/v1/tenants/{tenantId}/evaluation-queue/tasks`, and `GET /api/v1/tenants/{tenantId}/experiments/{experimentId}/runs` using placeholder UUIDs. This verifies only missing-session rejection, not role or cross-tenant authorization.
