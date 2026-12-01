---
phase: 92-built-image-recovery-demonstration
review_kind: non-phase change (v2.14.0 release PR, not yet pushed)
reviewed: 2026-12-01T01:57:53Z
reviewed_head: c6841aad8956f189aa7cf07ea3403e06e3e136fc
reviewed_base: 98bed220fb3867f3848846a4c0bbbdcdd6592033
branch: release-v2.14.0
depth: standard
depth_requested: standard
depth_actual: standard
files_reviewed: 4
files_reviewed_list:
  - CHANGELOG.md
  - pyproject.toml
  - triggarr/__init__.py
  - uv.lock
findings:
  critical: 0
  warning: 2
  info: 5
  total: 7
status: issues_found
---

# Phase 92 (release v2.14.0): Code Review Report

**Reviewed:** 2026-12-01T01:57:53Z
**Head:** `c6841aad8956f189aa7cf07ea3403e06e3e136fc` (branch `release-v2.14.0`, not pushed)
**Base:** `98bed220fb3867f3848846a4c0bbbdcdd6592033` (merge-base with `origin/main`; `origin/main` is this commit)
**Depth:** standard (requested standard, actual standard)
**Files Reviewed:** 4
**Status:** issues_found (no critical; 2 warnings; 5 info)

## Summary

Scope was the code-class diff of the release PR: `CHANGELOG.md` (new v2.14.0 entry),
`pyproject.toml` and `triggarr/__init__.py` (2.12.1 to 2.14.0) and `uv.lock` (version
bump plus Dependabot PR #61's versions). Every changelog sentence was checked against
the code, templates, README, Dockerfile and CI on this head.

The version bump, the release-identity rule, the lockfile's package set and the loguru
0.8.0 upgrade are all sound. A `v2.14.0` tag passes the identity check. Only the five
intended packages and the project entry moved in the lock, all forwards, all with
hashes. The redacting log sinks behave the same under loguru 0.8.0.

Two warnings, both about the state-file bullet (`CHANGELOG.md:19`):

- The bullet's wording is wrong for one of the two cases it names. A state file that
  can't be read gets no `state.json.corrupt` copy, and it never stopped Triggarr from
  starting.
- The headline promise ("a damaged `state.json` no longer stops Triggarr from
  starting") is still false for one kind of damage. A file holding bytes that are not
  valid UTF-8 still crashes startup on every attempt. This is old behavior, not new
  in this release, but the release now claims it is fixed.

The info items are smaller wording gaps, one unexplained lock-format change
(`revision = 5` to `3`), and the carried-forward tagging reminder.

Checks run on this head (working tree clean and HEAD unchanged before and after; no
file other than this report was written in the repository):

| Check | Result |
| --- | --- |
| `git rev-parse HEAD` | `c6841aad8956f189aa7cf07ea3403e06e3e136fc` |
| `git status --short` | empty before and after |
| Package-by-package parse of `uv.lock`, base vs head and `origin/main` vs head | changed: fastapi 0.162.4 to 0.162.5, loguru 0.7.3 to 0.8.0, playwright 1.65.0 to 1.65.1, pytest-asyncio 1.4.1 to 1.5.0, ruff 0.17.4 to 0.17.5, triggarr 2.12.1 to 2.14.0 (version only). No other package differs in any field. All moves are forwards (PEP 440). Every changed registry package has an sdist hash and a hash on every wheel. Header: `revision` 5 to 3 (IN-02). |
| `uv.lock` vs PR #61 head `07ee0219` | identical except `revision` (5 there, 3 here) and the triggarr version |
| `uv lock --check` (uv 0.12.17, the Dockerfile's pin) | resolved 55 packages, exit 0 |
| `uv export --locked --no-dev --no-emit-project` (Dockerfile command), scratch copy | exit 0; fastapi 0.162.5, loguru 0.8.0, hash-pinned |
| `pip-audit --strict --no-deps --disable-pip` 2.10.1 on that export | No known vulnerabilities found |
| loguru 0.8.0 exercise of `create_redacting_sink` / `create_buffer_sink` with a secret in the message, in a traceback local (diagnose output) and in an `ExceptionGroup`; `warnings` set to error | secret absent from stderr output (8 redactions); buffer entries one line, redacted, `viewer_message` honoured, exception summary `ExceptionGroup: grp [REDACTED] (1 sub-exception)`; no warnings |
| `uv run pytest -p no:cacheprovider tests/test_version.py tests/test_docs_accuracy.py tests/test_logging.py tests/test_telemetry.py tests/test_changelog.py` | 95 passed (full suite reported by requester: 4086 passed, 1 skipped; not re-run here) |
| `uv run ruff check --no-cache triggarr/ tests/` | All checks passed |
| `node --test .github/scripts/*.test.cjs` | 613 passed, 0 failed |
| `parseProjectVersion(pyproject)` + `validateReleaseIdentity({ref: "refs/tags/v2.14.0", packageVersion, imageVersion: "2.14.0"})` | returns `2.14.0` |
| `parse_changelog(..., latest_only=True)` | v2.14.0 renders 5 categories, 14 bullets; tags balanced (`ul` 5/5, `li` 14/14, `h3` 1/1, `h4` 5/5, `div` 1/1); no non-ASCII; no trailing whitespace. Backticks render literally, as in earlier entries. |
| Version identity | `2.14.0` in `pyproject.toml:7`, `triggarr/__init__.py:1`, and the `triggarr` package in `uv.lock` |

Convention rule packs: not applicable. The changed files are Markdown, TOML, a lockfile
and a one-line Python file. No pack covers them, so nothing was emitted.

## What was checked

### 1. Changelog claims against the code on this head

| Line | Claim | Verdict | Evidence |
| --- | --- | --- | --- |
| 9 | Timeout / dropped-after-send / server error is not resent; marked "unconfirmed"; card shows the count; later grab credited | Holds | `clients/base.py` `post()` + `_classify_command_error` (every 5xx and every non-allowlisted transport error raises `CommandDeliveryUnconfirmed`); `partials/cycle_grade.html` adds `, N unconfirmed`; history template shows `unconfirmed` |
| 9 | "Unconfirmed commands never mark a cycle as Failed" | Holds for the grade | `search/outcome.py:97` (`unconfirmed >= 1` grades Partial at worst). See IN-03 for the alert counter. |
| 9 | Single retry after a connection failure | Holds | `_NEVER_SENT` = ConnectError, ConnectTimeout, PoolTimeout, UnsupportedProtocol; one retry after 2 s; second failure of any unsent kind raises |
| 11 | Removed instance's waiting searches become "Instance removed", leave the pending limit, never credited to a same-name newcomer | Holds except for still-watched unconfirmed searches (IN-01) | `db.py:1600-1607` (`_CLOSE_OUT_SET_SQL`); close-out keyed on `instance_stable_id`; `instance_removed` is not in `PENDING_OUTCOMES` |
| 15 | Failed removal keeps the instance, row shows "was not removed" | Holds | `web/routes.py:1091` |
| 17 | Stale-tab save refused with "Settings not saved"; bad value says so; names ending `_` save | Holds | `routes.py:782-794` (instance-list fingerprint, missing token also refused, `?stale=1` / `?rejected=1`); `settings.html:18-36`; `rpartition("__")` then `partition("__")` at `routes.py:700-705` |
| 19 | Damaged `state.json` | Partly wrong (WR-01) and incomplete (WR-02) | `state.py:317-354` |
| 21 | Original backup plus the 3 most recent | Holds | `db.py:122` (`_MAX_RETAINED_TIMESTAMPED_BACKUPS = 3`), prune before and after the copy, canonical `.v{N}-backup` never matched |
| 23 | Failed startup closes what it opened; one failed close doesn't stop the others | Not traced line by line; consistent with `scheduler.py:800-806` (resources tracked as locals for cleanup) and the requester's passing suite |
| 27 | `libzstd1` CVE-2026-124851; build fails if not fixed | Holds | `Dockerfile:47,55,58` (`dpkg --compare-versions ... ge "1.5.7+dfsg-1+deb13u1"` in the `&&` chain). The CVE identifier matches the Dockerfile comment; not checked against an external database. |
| 31 | First-start relabel, one log line per app, no backup | Holds, with IN-01's exception | `scheduler.py:851-875`, `db.py:1700-1705` (one `info` line per app with a non-zero count); schema target is still v10, so `init_db` takes no backup on this upgrade either |
| 33 | Open tab refused once | Holds | a form without `instance_list_token` is refused |
| 37 | OTEL not supported; doesn't stop startup | Holds | matches `README.md:225` and `tests/test_telemetry.py` |
| 41 | CI proves recovery on the image | Holds, slightly loose (IN-05) | `ci.yml:249-280` `image-smoke` on the audited image; `release.yml:88-99` publishes that same image by ID; `_STATE_RECOVERY_CASES` = list / number / null; step G checks the four backups |
| 43 | Dependency updates | Holds | lock parse above |

### 2. Lockfile

Only the intended packages moved (see the table above). Runtime: loguru and fastapi.
Dev only: pytest-asyncio, ruff, playwright. Nothing moved backwards relative to
`origin/main`. No dependency edges changed. The lock is PR #61's lock with the
triggarr version bump, except for the format `revision` field (IN-02).

### 3. loguru 0.8.0

`triggarr/logging.py` is the only loguru setup. It uses `logger.remove()`, `logger.add()`
with two callable sinks and explicit string formats, and inside the sinks
`message.record` (`extra`, `message`, `exception.type`/`.value`, `time.strftime`,
`level.name`). Elsewhere in `triggarr/` only `logger.<level>(...)` with keyword
formatting and one `logger.bind(viewer_message=...)` (`routes.py:2483`) are used. There
is no `opt`, `catch`, `patch`, `enqueue`, `configure`, `level()` or stdlib intercept
handler. Running both sinks under 0.8.0 (table above) showed:

- the formatted output still ends with the traceback;
- `str(message)` is still the fully formatted text;
- record fields are unchanged;
- redaction covers the message, traceback locals and exception-group text.

No incompatibility found.

### 4. Version and release identity

`parseProjectVersion` reads exactly one `version` under `[project]` (`2.14.0`). The CI
image label is taken from the same field (`ci.yml:125-136`).
`validateReleaseIdentity` accepts `refs/tags/v2.14.0` with package `2.14.0` and image
`2.14.0`. The tag will pass identity. The separate exact-commit CI rule still applies
(IN-04).

## Narrative Findings (AI reviewer)

## Warnings

### WR-01: State-file bullet misdescribes the "can't be read" case and omits the unparseable case

**File:** `CHANGELOG.md:19` (behavior in `triggarr/state.py:297-314`, `333-345`)

**Issue:** The bullet says a damaged `state.json` "(valid JSON that isn't an object, or
a file that can't be read) no longer stops Triggarr from starting ... and keeps the bad
file as `state.json.corrupt`". The code does this:

- **Valid JSON that isn't an object:** new in this release. Starts with defaults,
  warns, writes a `.corrupt` copy. The bullet is correct here.
- **A file that can't be read (OSError):** `_start_with_defaults_for_unreadable_state_file`
  deliberately makes **no copy**, and its own warning says "no copy was made". It
  never stopped startup either: v2.12.1 already caught `OSError` and started with
  defaults. On both points the bullet is wrong for this case.
- **Content that isn't valid JSON (JSONDecodeError):** this already started with
  defaults in v2.12.1. What is new is that it now also gets a `.corrupt` copy. The
  bullet doesn't mention it, unless "can't be read" was meant to cover it, and then
  it contradicts the OSError path.

Also, `state.json.corrupt` is a **copy** made next to the original, overwritten on each
recovery. The original stays in place until the next state save replaces it.

**Effect:** A user whose `state.json` is unreadable (for example wrong owner after a
volume move) looks for `state.json.corrupt` and won't find it. The entry also
overstates what changed in this release.

**Fix:**
```markdown
  * A `state.json` that holds valid JSON but not an object (for example `[]` or `null`) no longer stops Triggarr from starting. Like a file that isn't valid JSON at all, it is now copied to `state.json.corrupt`, a warning is logged, and Triggarr starts with default state. A state file that can't be opened is left as it is and no copy is made; Triggarr starts with default state, as before.
```

### WR-02: A `state.json` containing bytes that are not valid UTF-8 still crashes startup

**File:** `triggarr/state.py:333-345` (caller `triggarr/search/scheduler.py:786`, outside the startup `try`)

**Issue:** `load_state` opens the file with `encoding="utf-8"` and catches only
`json.JSONDecodeError` and `OSError`. Invalid UTF-8 bytes raise `UnicodeDecodeError`,
which is a `ValueError` but not a `JSONDecodeError`, so it escapes. That happens at
the first line of the lifespan, so startup fails. Reproduced on this head:
`printf '{"a": "\xff\xfe"}' > state.json` makes `load_state` raise `UnicodeDecodeError`.
Very deep nesting (`[[[[...`) raises `RecursionError` the same way. This is not a
regression (v2.12.1 behaves the same), but `CHANGELOG.md:5` and `:19` now promise
that a damaged state file no longer stops startup, and random garbage from disk
damage usually includes invalid UTF-8. The CI smoke cases (`[]`, `42`, `null`) don't
cover it.

**Effect:** The container restarts in a loop until the user finds and deletes
`state.json` by hand. That is exactly what this release says it prevents.

**Fix:** Send it down the same path as unparseable content:
```python
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        return _recover_from_bad_state_file(
            resolved_state_path, f"content that could not be read as JSON ({type(exc).__name__})"
        )
```
For non-`JSONDecodeError` cases, keep the message to the type name, because
`str(UnicodeDecodeError)` includes a slice of the raw bytes. Add a unit test with
invalid UTF-8, and optionally a fourth `_STATE_RECOVERY_CASES` entry. If the fix
doesn't go into this release, narrow line 19 so it doesn't promise every kind of
damage.

## Info

### IN-01: "Instance removed" wording skips still-watched unconfirmed searches

**File:** `CHANGELOG.md:11`, `CHANGELOG.md:31` (behavior `triggarr/db.py:1600-1607`)

**Issue:** Both bullets say all waiting searches of a removed or unowned instance
become "Instance removed". A still-watched **unconfirmed** search becomes
`unconfirmed_expired` instead, shown as "unconfirmed" with a "watching stopped because
the instance was removed" tooltip. `README.md:67` documents this correctly.

**Fix:** Add "(a search still being watched as unconfirmed stays "unconfirmed", with a
note that watching stopped)" to line 11, or point to the README section.

### IN-02: `uv.lock` format revision went from 5 to 3

**File:** `uv.lock:2`

**Issue:** The base, `origin/main` and PR #61's head all have `revision = 5`. The
release commit writes `revision = 3`. Nothing else in the header changed. uv 0.12.17
accepts it (`uv lock --check` passes, and `uv lock` keeps 3). History shows the field
went 3 to 5 at `bfae334e` (Dependabot roll-up), so the release commit was probably
regenerated by a different uv than the one Dependabot uses. No runtime effect, but it
is a backwards move in the lock. The next Dependabot or relock will probably flip it
back, adding unrelated noise to a dependency diff.

**Fix:** Take PR #61's `uv.lock` byte-for-byte and change only the triggarr `version`
line. Or accept it and note it in the PR.

### IN-03: "Never mark a cycle as Failed" can be read as "never raise the repeated-error alert"

**File:** `CHANGELOG.md:9`

**Issue:** True for the grade (`outcome.py:97`). But in a cycle with no accepted command,
server-error replies still count toward Max Consecutive Failures
(`outcome.py:183-195`; `README.md:66`). The bullet only says "See 'What is still
uncertain'", and that README section doesn't cover the alert.

**Fix:** Add "Server-error replies can still count toward the Max Consecutive Failures
alert (see 'Search delivery limits' in the README)."

### IN-04: The `v2.14.0` tag must go on the `main` commit that push CI ran on (carried forward)

**File:** `.github/scripts/release-policy.cjs:67-83`, `.github/workflows/release.yml`

**Issue:** Release mechanics, not a defect in this diff. The preflight requires a
successful push CI run on `main` whose `head_sha` equals the tagged commit. After a
merge that is the merge commit, not `c6841aad`.

**Fix:** After merging, wait for push CI on `main` to succeed and tag that `main` head.

### IN-05: The CI bullet slightly overstates where the sensitivity was shown

**File:** `CHANGELOG.md:41`

**Issue:** CI runs the recovery checks on the CI-built audited image. The release later
publishes that same image after checking its ID, so "the published image" is fair.
"Each check fails if its fix is removed" was shown locally (Recipes 6 and 7,
`docs/ci-negative-demonstrations.md:69-74, 360-460`), not by CI. Those docs say
explicitly that this is not gate-enforcement evidence.

**Fix (optional):** "CI now checks, on the exact image that gets published, that
Triggarr recovers from a damaged state file and from repeated failed upgrades; each
check was shown locally to fail when its fix is removed."

## Set aside (needs ruling)

### SA-01: The startup sweep also closes pending rows with no stable ID, which can include rows of a still-configured instance

**Where:** `triggarr/db.py:1660-1700` (`close_out_orphaned_pending_searches`, decision A1), `CHANGELOG.md:31`
**Why excluded:** A deliberate design decision recorded in the docstring. Those rows
can never be tracked or credited by any instance, because selection is by stable ID.
**Effect if left as is:** On first start, a few old pending rows that lack a stable ID
(for example item-less rows imported from `state.json` for Radarr or Lidarr, which
the Legacy rule, Sonarr only, doesn't cover) show "Instance removed" in History. Their
tooltip says "This instance was removed before the search finished", even when the
instance still exists. The release note says "no configured instance owns", which is
true by stable ID but reads as "you removed it".
**Needs:** ruling from the developer: accept as is / reword the upgrade note ("or that
can no longer be matched to an instance") / defer.

### SA-02: No v2.13.0 entry between v2.12.1 and v2.14.0

**Where:** `CHANGELOG.md:3`, `CHANGELOG.md:45`
**Why excluded:** Owner decision: the v2.13 milestone shipped as v2.12.1 and there is
no v2.13.0. Release identity is unaffected.
**Effect if left as is:** A reader of the in-app changelog may wonder whether a release
is missing.
**Needs:** ruling from the developer: accept / add one line under v2.14.0 noting there
was no v2.13.0.

## Not verified

- **Full test suite, Docker build and image contents.** Taken from the request (4086
  passed, 1 skipped; image reports 2.14.0 / loguru 0.8.0 / fastapi 0.162.5). Not re-run
  here; targeted suites, ruff and node tests were.
- **Startup-failure cleanup and shutdown close ordering (`CHANGELOG.md:23`).** Not traced
  line by line.
- **CVE-2026-124851 and the fixed Debian version.** Checked only for consistency with the
  Dockerfile.
- **Open Dependabot alerts / PRs on GitHub.** Not queried. `pip-audit` on the locked
  runtime set is clean.
- **GitHub-side workflows.** No workflow was executed.

---

_Reviewed: 2026-12-01T01:57:53Z_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_
