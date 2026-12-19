# P3-09 blind-review contract

## Visibility

| Surface | Evaluator | Owner/Admin |
|---|---|---|
| Evaluation workspace, queue, history | Neutral Response A/B labels; no provider, model ID, or generation metadata | Same review surface |
| Assignment administration | No access | Model mappings shown |
| Submission detail | Neutral label; persisted review only | Neutral label; persisted review only |

`blindResponse` in `frontend/src/lib/blind-review.ts` creates evaluator presentation data by explicitly selecting allowed response fields. Assignment `presentationOrder` is persisted with the assignment. Existing assignments are normalized from their original entry order, preserving response IDs and scoring keys. Missing or inconsistent order is an error, not a reason to reshuffle. Labels derive from that order.

Frontend masking is a UX safeguard. Browser storage and developer tools can expose fixture identities. Production use requires server-side redaction and authorization.

## Known limits

The workspace still constructs an intermediate raw fixture assignment inside the client component. This should move into a repository/view-model boundary before claiming that evaluator components never receive raw metadata. Model-identifying text embedded in response body, prompt, or user-supplied run names is not screened. No server confidentiality guarantee exists.
