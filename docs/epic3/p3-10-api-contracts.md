# P3-10 proposed API contracts

# P3-14 update

The P3-14 contract in [p3-14-authentication-contract.md](p3-14-authentication-contract.md)
supersedes the recovery-route and browser-CSRF descriptions below. Public
password recovery/reset routes are disabled; cookie-authenticated evaluation
mutations and logout require a session-bound CSRF token.

## Backend implementation update (2026-12-19)

The endpoint table below was a **proposal**; the user has since approved the backend foundation. `app/api/v1/evaluations.py` now implements rubric, assignment, queue, submission and history routes plus `PUT R/evaluation-queue/tasks/{task_id}/draft` with `{criteria,feedback,expected_revision}` and response `{revision,updated_at}`. Queue/list routes accept bounded `limit`, opaque `cursor` (and compatible `offset`), and return `items,next_cursor`. Browser frontend integration has not happened. The migration and evaluation lifecycle security tests passed in a disposable PostgreSQL database; this is not a live deployment or frontend acceptance result.

Evaluator access to identity-bearing experiment/run/result routes is denied via `READ_IDENTITY_RESULTS`; Owner/Admin and Viewer retain it. Evaluator task/history serializers include only neutral labels and safe snapshots. V1 preserves original prompt and response text, which may themselves name a model. This is an accepted residual content risk. P3-09 remains **Blocked** pending database security tests and frontend integration.


**All evaluation endpoints below are Proposed and unapproved.** Existing routes are identified explicitly. `tenant_id`, membership, role and task ownership must come from server state; browser-supplied role, reviewer and model identity are never authorization inputs. Paths use the configured `/api/v1` prefix (`app/api/router.py:9-13`). UUIDs are internal; `task_id` and `submission_id` are opaque random UUIDs. All timestamps are UTC ISO 8601. Lists below use `limit` 1–100 (default 25), opaque `cursor`, `next_cursor`, and stable `(created_at,id)` or `(updated_at,id)` ordering. Reject unknown filters with 422.

## Existing authentication and operational contract

**Implemented.** `POST /auth/signup` accepts `{name,email,password,workspace_name}` and returns 201 `{user_id,tenant_id,tenant_name}` (`app/api/v1/auth.py:98-121,209-236`). `POST /auth/web/signup` accepts the same input, returns 201 `{tenant_id,authenticated}`, and sets a secure HttpOnly `__Host-evalforge_session` cookie if auto-login succeeds (`app/api/v1/web_auth.py:103-143`). The account and Owner membership are committed together (`app/auth/signup.py:24-66`); auto-login is a subsequent operation, so `authenticated:false` is a real outcome and must route to sign-in. Slug suffixes are random (`signup.py:39`), not deterministic. `POST /auth/register` creates identity only and remains for compatibility. Login/refresh/logout token endpoints use `TokenResponse {access_token,refresh_token,token_type,expires_in}` (`auth.py:40-88,238-319`); browser login/logout and `GET /auth/web/me/tenants` use cookie sessions (`web_auth.py:61-186`). Browser mutating endpoints require matching `Origin` (`web_auth.py:40-44`). `GET /auth/me` and `/auth/me/tenants` are bearer endpoints. `POST /auth/password-recovery` and `/auth/web/password-recovery` return generic 202 if delivery is configured; reset returns 204, consumes one token and revokes refresh tokens (`auth.py:357-389`; `recovery.py:91-121`). Reset lifetime is 60 minutes; access tokens default to 15 minutes (`recovery.py:55`; `app/core/config.py:38`). Existing token and browser routes are separate contracts.

**Extension Required I1:** document or add a browser identity/permissions bootstrap; expose no client-authoritative role. Decide email verification. Preserve existing response shapes for compatibility. Operational dataset, provider, experiment, run and result paths remain as inventoried in `p3-10-api-inventory.md`; existing result payload is never used as blind task data. Current Evaluators can still call the identity-bearing operational result route through `READ_RESULTS`; correlating response text or IDs may defeat blind review. This cross-route access is an explicit unresolved P3-09 blocker and requires an approved policy before claiming anonymity.

## Proposed resource model and routes

`R=/api/v1/tenants/{tenant_id}`. Every write requires current active membership and rechecks it inside the transaction. Manager means Owner/Admin with proposed `rubric:manage` or `assignment:manage` permission; reviewer means Owner/Admin/Evaluator with `evaluation:perform` *and* an active task assigned to their user ID. No proposed route accepts a user ID to widen reviewer reads.

| Method/path | Request and response | Authorization, conflict and status |
|---|---|---|
| `GET R/rubrics?status=&search=&limit=&cursor=` | `{items:[RubricSummary],next_cursor}`; summary has `id,name,description,latest_version,status,updated_at` | Manager only; includes drafts and published summaries. 200. Evaluators receive only the rubric version embedded in their own blind task/history projection. |
| `POST R/rubrics` | `{name,description}` → 201 draft `{id,version:0,revision:1,...}` | Manager; 409 duplicate tenant name. |
| `GET/PATCH R/rubrics/{rubric_id}` | GET draft or published metadata; PATCH `{name?,description?,criteria?}` with `If-Match: "revision"` → updated draft | Manager for GET and PATCH; PATCH is draft-only. 409 if published, 412 stale revision. |
| `GET R/rubrics/{rubric_id}/versions/{version}` | Full immutable rubric version including `criteria`, `published_at` | Manager, or Evaluator/Owner/Admin when the published version is pinned to their own task/submission. 404 for unassigned or cross-tenant version. |
| `POST R/rubrics/{rubric_id}/publish` | `{expected_revision}` → 201 immutable version `{id,rubric_id,version,criteria,published_at}` | Manager; validate every criterion, positive weights summing to 100, numeric scale or pass/fail, unique criterion keys; 409 concurrent publish. |
| `POST R/evaluation-assignments` | `{run_id,rubric_version_id,items:[{response_id,reviewer_id}]}` → 201 `{id,created_at,task_count}` | Manager; each response completed, nonempty, same tenant/run; reviewer active member with perform permission; 409 existing active task. Server creates order and snapshots. |
| `GET R/evaluation-assignments?status=&limit=&cursor=`; `GET R/evaluation-assignments/{assignment_id}` | Manager view with response↔model mapping, reviewer and task state | Manager only. This view must never be returned by evaluator queue/task routes. |
| `POST R/evaluation-assignments/{assignment_id}/tasks/{task_id}/reassign` | `{reviewer_id,expected_revision,reason}` → 200 task admin view | Manager; only pending/unsubmitted task; 409 completed/cancelled; 412 stale revision. New task generation and order policy in lifecycle below. |
| `POST R/evaluation-assignments/{assignment_id}/cancel` | `{expected_revision,reason}` → 200 assignment | Manager; submitted history retained; open tasks cancelled. 409 already terminal or 412 stale. |
| `GET R/evaluation-queue/summary` | `{pending,in_progress,submitted}` | Reviewer; counts only own tasks. |
| `GET R/evaluation-queue/tasks?status=&rubric_id=&search=&limit=&cursor=` | `{items:[BlindTaskSummary],next_cursor}` | Reviewer; own active tasks only, no model or provider fields. Search only safe neutral labels/rubric names; avoid raw run names. |
| `GET R/evaluation-queue/tasks/{task_id}` | `BlindTaskDetail` below | Reviewer owns active task; 404 for another user/tenant. Submitted task may redirect/link to history without leaking detail. |
| `POST R/evaluation-queue/tasks/{task_id}/submissions` | `{criteria:[{criterion_key,value,rationale?}],feedback?,expected_revision}` plus `Idempotency-Key` → 201 `{submission_id,submitted_at,status:"submitted"}` | Reviewer owns pending task; transaction pins rubric version and response snapshot. After commit, the same author may replay the same key/body against the submitted task to obtain the original result; same key+different body 409; stale revision 412; validation 422. |
| `GET R/evaluation-history?limit=&cursor=&rubric_id=`; `GET R/evaluation-history/{submission_id}` | Own submitted summaries and read-only detail, using blind projection | Reviewer owns submission; 404 otherwise. No fabricated detail for seeded completed state. |

### Proposed schemas and examples

A published criterion is `{key,label,kind:"numeric"|"pass_fail",weight,required,scale?:{min,max,step},allow_na,allow_unable,require_rationale,guidance}`. Numeric `value` is a number on the configured scale; pass/fail is `"pass"` or `"fail"`; exceptional values are separate strings `"not_applicable"` and `"unable_to_verify"`, allowed only by criterion configuration. Reject duplicate or unknown keys, omitted required values, invalid rationale and non-finite numbers with 422. Version content is immutable. Assignments reference `rubric_version_id`; submissions store the version ID and a normalized score snapshot. The aggregate-score formula remains an open decision; no aggregate is returned.

`BlindTaskSummary` is `{task_id,assignment_id,neutral_label,status,rubric:{id,name,version},updated_at}`. `BlindTaskDetail` adds `{position,total,prompt,context,response_text,criteria,feedback_allowed,revision}`. It **excludes** `response_id`, dataset item ID, experiment/run/model IDs, provider/configuration IDs, model/provider names, provider response ID, tokens, latency, finish/error metadata, raw metadata and model-derived URL fragments. Neutral label (`Response A`, `Response B`, …) and position are generated from immutable server `presentation_order`; opaque `task_id` is stable but cannot encode those identities. New task generation on reassignment receives a new opaque task ID; the original task is closed, preserving its audit trail. Manager mappings stay behind a separate authorized administration endpoint. User content may itself identify a model; see the policy decision in `p3-10-gap-analysis.md`.

Proposed create request:
```json
{"run_id":"5b24e984-9524-4c08-a27e-7f42967ae81b","rubric_version_id":"3c08099b-2ed1-4c60-a238-dd7b7c341fed","items":[{"response_id":"c565bdf3-6e20-4429-81dc-15b4b7ae91e0","reviewer_id":"6f068518-5f94-4583-b1fb-75c02dce438b"}]}
```
Proposed blind task response:
```json
{"task_id":"17a2d99a-c254-44b9-9301-55b74a145eee","assignment_id":"861690f8-2b11-47f5-a204-3f7a7700fa73","neutral_label":"Response A","position":1,"total":2,"status":"pending","prompt":"Summarize the text","context":null,"response_text":"A concise summary.","rubric":{"id":"3c08099b-2ed1-4c60-a238-dd7b7c341fed","name":"Quality","version":2},"criteria":[{"key":"accuracy","label":"Accuracy","kind":"numeric","weight":100,"required":true,"scale":{"min":1,"max":5,"step":1},"allow_na":false,"allow_unable":false,"require_rationale":false,"guidance":"Check factual accuracy"}],"feedback_allowed":true,"revision":1}
```
Proposed submit request/response:
```json
{"criteria":[{"criterion_key":"accuracy","value":5,"rationale":"Accurate"}],"feedback":"Clear response","expected_revision":1}
```
```json
{"submission_id":"9b10436e-e64f-4c2f-8839-0dc18c7014e8","submitted_at":"2026-12-19T10:00:00Z","status":"submitted"}
```
History detail repeats the safe response/rubric snapshot and submitted scores, feedback and timestamp, never the restricted mapping. Submission details are viewable only if a real submission row exists.

## Lifecycle, idempotency and draft boundary

Task states: `pending → submitted`, `pending → cancelled`, and `pending → reassigned` (terminal old generation). `in_progress` is a UI-derived state from the local draft, not a persisted server state in this proposal. A new generation after reassignment is `pending`; submitted history, if any, is immutable. At most one pending or submitted task per `(tenant_id,response_id)` is enforced by a partial unique index; reassignment closes the old task before creating a new generation. A submitted response cannot be assigned again in this single-review proposal. Assignment batch is `open` while any task is pending, `completed` when all have submissions, `cancelled` when explicitly cancelled; mixed terminal states are summarized, not silently treated as submitted. Submission locks the task and membership, checks response/rubric pins, writes exactly one immutable record, marks task submitted and commits atomically. A unique `(tenant_id,task_id)` submission constraint plus idempotency key/body hash prevents duplicate final judgments. Local-only draft persistence remains in `frontend/src/components/evaluation-workspace.tsx:202-236`; **no draft API is proposed**. A local draft cannot override a submitted or reassigned server state.

## Errors and compatibility

Existing backend error shapes differ: auth `APIContractError` produces `{ "detail": "..." }`, while non-auth `ApplicationError` produces `{ "error": {"code":"...","message":"..."} }` (`app/core/exceptions.py:15-105`). **Proposed** evaluation APIs use the latter envelope with stable codes and safe optional `details`/`request_id`; extending the shared handler must not break existing `/auth` clients. Example: `{"error":{"code":"stale_revision","message":"This task changed. Reload it.","details":{"current_revision":2}},"request_id":"..."}`. Never include raw model/provider identifiers or user-submitted secrets in errors.

| HTTP | Proposed code and case |
|---|---|
| 400 | `invalid_state`: ineligible response or impossible transition when request is structurally valid. |
| 401 | `authentication_required`: no valid session; existing auth endpoints retain their current `detail` shape. |
| 403 | `permission_denied`: known tenant but insufficient action permission. |
| 404 | `not_found`: nonexistent, cross-tenant or another reviewer's task/submission; avoid enumeration. |
| 409 | `duplicate_assignment`, `already_submitted`, `idempotency_conflict`, `rubric_published` or lifecycle conflict. |
| 412 | `stale_revision`: `If-Match`/`expected_revision` mismatch. |
| 422 | `validation_error`: unknown criterion, invalid score, missing required rationale, bad query. |
| 429 | `rate_limited`: rate policy, with `Retry-After`; auth already rate limits (`app/api/v1/auth.py:172-389`). |

Negative cases requiring tests: another tenant's UUID returns 404; another reviewer's task ID returns 404; Viewer submit returns 403; a revoked reviewer receives no task payload; two concurrent submissions produce one row and one deterministic conflict/idempotent replay; incomplete scores return 422; direct operational result remains guarded by its existing permission but is never linked from a blind payload.
