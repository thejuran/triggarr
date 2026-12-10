# Phase 95: Compatibility Verification - Discussion Log

> **Audit trail only.** Do not use as input to planning, research, or execution agents.
> Decisions are captured in 95-CONTEXT.md.

**Date:** 2026-12-02
**Phase:** 95-compatibility-verification
**Areas discussed:** Proxy matrix permanence, Defects the matrix finds, Live production walkthrough, Proxy docs shape

## Proxy matrix permanence

| Option | Selected |
|--------|----------|
| Required on every PR (pinned proxy images) | ✓ |
| Release preflight only | |
| One-time evidence | |

## Defects the matrix finds

**Handling of reproduced defects**

| Option | Selected |
|--------|----------|
| Phase 94 rules (exploitable and sign-in-blocking issues always fixed; small fixes here; large minor fixes go to the owner) | ✓ |
| Fix everything here | |
| Record, then decide | |

**Proxy setting vs code change**

| Option | Selected |
|--------|----------|
| A documented standard proxy setting counts as supported | ✓ |
| Work with each proxy's defaults (change code to fit) | |

## Live production walkthrough

**Who drives the browser**

| Option | Selected |
|--------|----------|
| Owner logs in, Claude inspects via the Chrome extension | ✓ |
| Owner runs it, Claude records | |
| Temporary test password | |

**Live state-changing request**

| Option | Selected |
|--------|----------|
| Save Settings unchanged | ✓ |
| Trigger a manual search | |

**Redeploy**

| Option | Selected |
|--------|----------|
| Claude redeploys over ssh after the owner says go, and verifies the running image | ✓ |
| Owner redeploys | |

## Proxy docs shape

| Option | Selected |
|--------|----------|
| Tested example files used by CI; README links to them and names the tested versions | ✓ |
| README prose only | |

## Claude's Discretion

- Location and naming of the example files
- How HTTPS is provided in the matrix
- Browser engines used by the matrix
- The pre-v2.15 hash fixture
- How the burst test is staged and its timing tolerance
- How the CI job is structured
- The format of the walkthrough record

## Deferred Ideas

None.

## Session note

A session hook flagged 2 logged Phase 94 decisions as possibly contradicting PROJECT.md rules (fadd32ad7d166776 and e7c38d1cc51f4dad). Claude judged both to be false matches and recommended no rewrite. The rules are unchanged.
