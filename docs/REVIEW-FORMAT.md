# Review & work registration standard (dot/1)

1. Register every change on an issue first. Use `[task]`, `[bug]`, or `[calibration]` and the matching template.
2. Link that issue in the PR (`Closes #N`). Use a `fix|feat|test|refactor|docs|chore(area): ...` title and the PR template. Issues and PRs each carry one fenced JSON metadata block with `format: dot/1`, `project: sculta-blood`, and `stack: blood@0.0.24`. The PR body is a current-state snapshot, not history.
3. Post verdicts as append-only comments. The first line is `OVERALL <n>/100 PASS|HOLD`, the only `/100` in the comment. Include one fenced JSON block meeting the contract below. Gate: 95; maximum 10 review rounds per PR.
4. Use `sculta-blood/blood@0.0.24` as the review profile. Consider Dot's evidence and require the exact-head Astra final gate and green exact-head CI before merging; explicit holds still apply.
5. A reconfirmation is unscored and never upgrades HOLD. Record outcomes separately: comparator, delta, false positives/negatives, and lifecycle (sent, acknowledged, applied, merged).
6. Extract raw Markdown via the API, not rendered HTML. Dedupe on repo + PR + head + reviewer + round so verdicts from different reviewers stay separate. Invalid format is INVALID; never infer PASS. Never overwrite historical scores.

## Verdict JSON contract

Required fields and types are strict (unknown fields are allowed):

| Field | Type | Rule |
|---|---|---|
| format | string | exactly `dot/1` |
| kind | string | exactly `verdict` |
| reviewer | string | non-empty, e.g. `dot` |
| profile | string | exactly `sculta-blood/blood@0.0.24` |
| round | integer | >= 1, increments per re-review of the PR |
| head | string | full 40-hex commit SHA reviewed |
| ci | string | `pass` \| `fail` \| `pending` \| `missing` |
| ci_ref | array of positive integer run IDs, or null | non-empty array for `pass` or `fail`; null for `pending` or `missing` |
| audit | array of strings | non-empty; anchors actually checked. PASS requires a run ID or CI check result at `head` in at least one entry |
| findings | array of objects | each has string fields `id`, `p`, `at`, `case`, `fix`, `test`; `p` is `P1`, `P2`, or `P3`. Use file:line and a reachable failing case. Empty array means no findings |
| raw, cap | integers | required at 95 or above; state explicitly and identically in prose and JSON |
| semantic_hunt | array of strings | required at 95 or above; 3–6 material checks including a sibling sweep, identical to the prose hunt |

`raw = 100 - 12*P1 - 6*P2 - 2*P3`; `cap = 84` if any P1 or `ci != pass`, else `89` if any P2, else `100`. `OVERALL = min(raw, cap)`. A final PASS requires an OVERALL of at least 95 and the evidence below. Check cited run status and SHA on GitHub: a synthetic merge-only run, branch name, or PR badge alone does not prove CI tested `head`. For this workflow, also verify the `Verify exact checkout` step reports the same SHA.

### Example verdict (illustrative only)

````markdown
OVERALL 100/100 PASS

Raw: 100. Cap: 100.

- Verified checkout SHA and successful x86_64 check, build and smoke in run 123456789.
- Checked that a native test refusal other than the single empty selection fails the job.
- Sibling sweep: checked quiet handling for all four marker families, missing root and scan I/O errors.

```json
{
  "format": "dot/1",
  "kind": "verdict",
  "reviewer": "dot",
  "profile": "sculta-blood/blood@0.0.24",
  "round": 1,
  "head": "0123456789abcdef0123456789abcdef01234567",
  "ci": "pass",
  "ci_ref": [123456789],
  "audit": ["CI run 123456789 passed with checkout at 0123456789abcdef0123456789abcdef01234567"],
  "findings": [],
  "raw": 100,
  "cap": 100,
  "semantic_hunt": [
    "Verified checkout SHA and successful x86_64 check, build and smoke in run 123456789.",
    "Checked that a native test refusal other than the single empty selection fails the job.",
    "Sibling sweep: checked quiet handling for all four marker families, missing root and scan I/O errors."
  ]
}
```
````

Malformed examples (INVALID, not HOLD-with-score): missing `head`; `ci: "pass"` with `ci_ref: null`, `[]` or `[0]`; PASS with an empty audit or without an exact-head CI anchor; a second `/100` in the comment. A schema-valid but unverifiable CI reference cannot support PASS.

## Semantic-hunt addendum

1. For a final verdict at 95 or above, perform 3–6 material checks at the exact head, including a sibling sweep of related paths or variants. For this profile, look for scope-appropriate risks such as OBJ/pipe/GLB equivalence drift, malformed input returning success, and check/receipt/smoke failures misreported as clean.
2. Record the same checks verbatim in prose and `semantic_hunt`; state the same raw score and cap in prose and JSON.
3. Incomplete evidence is provisional and ineligible for the gate. Do not issue a final PASS until a new round completes the hunt; do not invent a numeric cap (such as 94).
4. Do not rescore, edit, or retroactively invalidate historical verdicts under this addendum.

## CI sequence (append-only)

1. Before CI completes on the reviewed SHA, round N records `ci: pending`, `ci_ref: null`, cap 84 and HOLD. Missing CI also caps at 84.
2. When CI completes on that same SHA, post round N+1 with `ci: pass` or `ci: fail` and the exact-head run reference. Do not edit round N.
3. If the head changes, prior verdicts are stale for the gate. Start a new round at the new head; the latest otherwise eligible round at the current head decides.
