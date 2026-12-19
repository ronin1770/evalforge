# P3-09 acceptance matrix

Status: **Not accepted**. Automated unit tests pass, but browser journeys, axe scans, and manual accessibility QA remain unverified.

| Journey | Result | Related criteria | Evidence / blocker |
|---|---|---|---|
| J01 registration and sign-in | Blocked | AC05, AC08, AC11 | Browser auth contract needs deterministic intercept fixtures |
| J02 rubric publishing | Blocked | AC05, AC11 | No P3-09 Playwright journey |
| J03 assignment creation | Blocked | AC02, AC05 | No P3-09 Playwright journey |
| J04 queue review | Partial | AC01, AC02 | Neutral labels in queue; browser verification pending |
| J05 draft resume | Partial | AC02, AC07 | Existing draft unit coverage; browser reload verification pending |
| J06 submission/history | Partial | AC01, AC06 | Persisted detail selector exists; browser verification pending |
| J07 missing detail | Partial | AC06, AC07 | Existing unit coverage; browser verification pending |
| J08 Viewer | Blocked | AC04, AC05 | Browser permission audit pending |
| J09 administrative mapping | Blocked | AC04, AC05 | Browser role audit pending |
| J10 keyboard, screen reader, responsive | Blocked | AC08, AC09, AC10 | Manual QA and axe pending |
| J11 corrupt draft and stale response | Partial | AC02, AC07 | Recovery UI and stale order handling present; browser verification pending |

| Criterion | Status |
|---|---|
| AC01 | Partial: direct workspace disclosure removed; full surface and accessible-output audit pending |
| AC02 | Partial: persisted order and unit tests; browser journey pending |
| AC03 | Partial: explicit field selection; intermediate raw fixture in workspace remains |
| AC04 | Pending role audit |
| AC05 | Fail: critical journeys unverified |
| AC06 | Partial: persisted submission selector and existing tests |
| AC07 | Partial: legacy normalization and corrupt draft action; browser audit pending |
| AC08 | Pending manual keyboard QA |
| AC09 | Pending axe and screen-reader QA |
| AC10 | Pending responsive and zoom QA |
| AC11 | Fail: deterministic P3-09 Playwright suite absent |
| AC12 | Partial: this evidence records pending checks; browser findings still needed |
