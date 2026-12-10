---
phase: 95-compatibility-verification
plan: 10
subsystem: docs
tags: [docs, reverse-proxy, compat, in-sync-test]
requires: [95-07, 95-08, 95-09]
provides:
  - "docs/reverse-proxy/README.md: guide to the ten tested example files"
  - "tests/test_compat_docs_in_sync.py: no-Docker test tying the docs to tests/compat/proxies.py"
affects: [README.md, SECURITY.md]
key-files:
  created: [docs/reverse-proxy/README.md, tests/test_compat_docs_in_sync.py]
  modified: [README.md, SECURITY.md]
requirements-completed: [COMPAT-03]
completed: 2026-12-06
---

# Phase 95 Plan 10: Proxy documentation from the tested facts

The README Reverse Proxy section and a new guide in `docs/reverse-proxy/` now describe only what the matrix observed, and a test fails if the docs and `tests/compat/proxies.py` drift apart.

## Commits

- `251c4780` test(95-10): proxy docs must match the tested files (RED: 5 failed, 3 passed)
- `944d047f` docs(95-10): reverse-proxy guide from the tested examples
- `4fe9ecd0` docs(95-10): README reverse-proxy section from the tested examples

## Doc changes

- docs/reverse-proxy/README.md (new): what the files are, a table of file, proxy, purpose and recommendation (the default-Host nginx file is marked explanation only; `swag-style.conf` for 443, `swag-style-custom-port.conf` for other ports), the four settings every setup needs, what you see when one is missing (Forbidden on a rewritten Host and on SWAG-style `Host $host` off port 443; an unlisted proxy still signs in but the cookie is not Secure and everyone shares one limit; a sub-path with the prefix left in), tested versions (nginx 1.31.10, Traefik 3.8.0, Caddy 2.11.9), how to refresh the pinned images, and the note that linuxserver/swag is not used.
- README.md: new block under the section's opening paragraph (link to the directory and guide, tested versions, four required settings, Forbidden on a rewritten Host with the fix, X-Forwarded-Host not trusted); the unlisted-proxy paragraph now says browser sign-in, saving settings and signing out still work, lists the two degraded things, and says listing the proxy is still right; one sentence in the sub-path example naming the three sub-path files; ROOT_PATH row gained "Links, forms and redirects are paths under this prefix."
- SECURITY.md: one sentence on the Session cookies bullet: an unlisted proxy still gets a working sign-in, but its cookie is not marked Secure.

No doc says `/login/` is unreachable or that the form points at the upstream name. R11 was taken from `R11_HOST_REWRITE: correct` (95-16 SUMMARY and 95-MATRIX-VERDICTS.md), not 95-05.

## Results (observed)

- `uv run pytest tests/ -q -p no:cacheprovider`: 5016 passed, 1 skipped, exit 0 (final state, after the last wording change).
- `uv run ruff check triggarr/ tests/`: all checks passed.
- `tests/test_compat_docs_in_sync.py` (8 collected tests), `tests/test_docs_accuracy.py`, `tests/test_compat_package.py`: green.
- Acceptance greps: `ls docs/reverse-proxy | wc -l` prints 11; no `TRUSTED_PROXY_IPS=*` line without "not"; no "unreachable" in either README; the three subsection titles remain; RED commit precedes the docs commits; no file under `triggarr/` changed.
- Docker matrix not re-run: this plan changed only docs and a no-Docker test.

## Deviations from Plan

**1. [Rule 1 - Bug] Wording changed to satisfy the existing `tests/test_docs_accuracy.py::test_x_forwarded_host_is_only_mentioned_as_not_trusted`**
- **Found during:** full suite after Task 2.
- **Issue:** the existing test requires the exact phrase "not trusted" in any sentence naming X-Forwarded-Host in README.md; my first wording said "ignores".
- **Fix:** both docs now say "`X-Forwarded-Host` is not trusted and ignored by Triggarr". The existing test is unchanged.
- **Cost if wrong:** none; wording only.

**2. [Choice inside the plan] Forbidden test skips instead of failing when the owner-decision record is absent.** `test_forbidden_symptom_is_explained_when_confirmed` is parametrized over README and guide, and skips if `95-OWNER-DECISIONS.md` cannot be found by glob (for example after the phase directory is archived). Cost if wrong: the check would silently not run after archival; it runs now (HOST_REWRITE_DEFAULT: document-setting).

**3. 95-18 vs 95-09 "Docs to update":** the two lists are identical in content; 95-09 only trims the ROOT_PATH and SECURITY.md entries to "optionally". I applied both optional additions (ROOT_PATH sentence, SECURITY.md sentence) because both are accurate and covered by the guidance in the plan's facts block.

## Assumption Drift (advisory)

- **Found during:** reading inputs. **Planned:** nginx default Host handling: form points at upstream (95-OWNER-DECISIONS.md text, written 2026-12-02). **Actual:** the page loads and submitting is refused ("Forbidden"); the form no longer points at the upstream name (verdict rows nginx-host-rewrite and swag-style-custom-port, after plans 95-15 and 95-16). **Why:** M20 fix. **Cost if wrong:** docs would describe a symptom that no longer occurs. 95-OWNER-DECISIONS.md still carries the old sentence; not edited here (planning record).

## Known Stubs

None.

## Threat Flags

None. Docs and one no-Docker test only; `TRUSTED_PROXY_IPS=*` appears only in warning lines, no example file gained trust settings, X-Forwarded-Host is described only as not trusted (T-95-48, T-95-49); examples keep the generic names (T-95-52).

## Self-Check: PASSED

Files found: docs/reverse-proxy/README.md, tests/test_compat_docs_in_sync.py, README.md, SECURITY.md. Commits found: 251c4780, 944d047f, 4fe9ecd0. STATE.md, ROADMAP.md and REQUIREMENTS.md not edited.
