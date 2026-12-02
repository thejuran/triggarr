# Phase 93 merge hold

## Decision

Phase 93 is not merged to `main` on its own (owner decision D-01). Production runs the `:main` image, so merging Phase 93 alone would put the faster Basic-auth password check into production without a failed-attempt limit, even with no version release. Direct-only access to production is not treated as enough protection against password guessing.

## Order

Owner decision D-02:

1. Open the Phase 93 PR and run its review and owner acceptance as normal.
2. Build Phase 94 on top of the branch `phase-93-password-hashing-off-event-loop`.
3. Merge Phase 93, then Phase 94, only when both have passed their checks.
4. Redeploy production only after both are merged.

## What acceptance means here

Owner decision D-03: accepting the Phase 93 PR does not lift the hold. An owner instruction to merge Phase 93 before Phase 94 has passed its checks is a change to decision D-01 and must be stated as such by the owner. Nobody infers it from acceptance.

## Scope of the hold

This milestone (v2.15) only. It does not change the one-PR-per-phase rule: each phase still gets its own PR.

## Wording to use

PR description paragraph, to go at the top of the Phase 93 PR body:

> MERGE HOLD (owner decisions D-01..D-03, Phase 93): do not merge this PR on its own. Production follows the `:main` image, and this PR moves the Basic-auth password check off the event loop without a failed-attempt limit, which arrives in Phase 94 (RLIM-02). Review and acceptance proceed as normal. Acceptance does not lift the hold. Merge order: this PR, then the Phase 94 PR, only after both have passed their checks; redeploy production only after both are merged.

Checkpoint record line, to go in every checkpoint record for a Phase 93 PR head:

> Merge status: merge held for Phase 94 (D-01..D-03). When this head is accepted, record it as: accepted, merge held for Phase 94.

STATE.md wording once the owner has accepted the PR:

> Phase 93: accepted, merge held for Phase 94 (D-01..D-03); not merged.

## Who applies the wording

The PR description and the checkpoint records are written when the PR is opened and at each checkpoint, after plan 93-05. Whoever opens the PR and records a checkpoint pastes the matching block above. Plan 93-05 applied the STATE.md and ROADMAP.md parts.
