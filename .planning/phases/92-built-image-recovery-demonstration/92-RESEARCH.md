# Phase 92: Built-Image Recovery Demonstration - Research

**Researched:** 2026-11-30
**Domain:** Docker-based CI smoke harness (Python, stdlib + loguru), SQLite migration backups, JSON state recovery
**Confidence:** HIGH (every behavior below was reproduced against a locally built image of HEAD `831702da`, Docker 29.9.3, SQLite 3.46.1, Python 3.13.18)

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions
- **D-01:** Evidence is local only: a throwaway image with the pre-fix code, never pushed. No deliberately broken draft PRs.
- **D-02:** For each fix (Phase 87 non-object state recovery, Phase 88 bounded backups), keep: fixed image: the recovery check passes; pre-fix image: the same check fails for the expected recovery defect, not a build or setup error; reproducibility: source revisions, the exact revert or patch, image identifiers, commands, exit codes and logs.
- **D-03:** The without-fix demonstrations are one-time and recorded, not part of every CI run. The positive recovery checks run in every CI run. No pre-fix implementation is kept in the permanent test harness. Repeat the demonstration whenever the recovery checks or the relevant CI wiring materially change.
- **D-04:** Evidence lives as new reproducible recipes in `docs/ci-negative-demonstrations.md` (Phase 82 format), each linking to durable logs in this phase folder. Record both the fixed-image pass and the pre-fix-image failure, with expected versus observed failure.
- **D-05:** Both recovery checks run inside the existing required `image-smoke` job, as new steps of `tests/harness/image_smoke.py`. No new CI job, no change to the required-job list.
- **D-06:** Each check has a distinct step name and useful failure logs; any failure produces a non-zero job result.
- **D-07:** Each recovery check uses its own fresh containers and clean volume, so it cannot affect the other smoke checks and results do not depend on order. Within a check, the same volume is reused across its restarts or upgrade attempts. Container logs are captured before cleanup, and cleanup runs even when the check fails.
- **D-08:** Wiring proof: a permanent test asserts that the image-smoke entry point runs both recovery checks and that a failure in either produces a non-zero exit, plus a recorded local demonstration of that failure propagation. Combined with the existing guard that `CI ready` requires `image-smoke`, this is described as verified CI wiring and local failure propagation, never as an observed GitHub rejection of a broken PR.
- **D-09:** Inject each of `[]`, `42` and `null`, each in its own isolated run. Truncated JSON is out of scope.
- **D-10:** For each injected value, assert all of: container starts successfully, `/health` OK and the admin can log in; the recovered `state.json` parses as a JSON object; the set-aside copy (`state.json.corrupt`) holds exactly the injected bytes; one recovery warning in the container log, matched by meaning, with no recovery-related traceback; a second restart starts cleanly and produces no new corruption-recovery warning.
- **D-11:** Stage the failure with a genuine older-schema database plus a real obstacle the migration cannot pass. The image's own backup and migration path runs. No test-only failure switch in the product.
- **D-12:** The blocker must fail after the backup is created, behave the same way on all six attempts, and leave the source database at the old schema.
- **D-13:** Six failed attempts on the same volume. After the sixth, exactly four backups remain: the original (canonical `<db>.v{current}-backup`) plus the three most recent timestamped retry backups.
- **D-14:** Every attempt must show: a non-zero exit; a migration error identifying the chosen blocker (by meaning); evidence a new backup was created, by comparing backup file names before and after (not counts). On attempt 1 also verify creation of the original backup. An unrelated startup failure must never count as a pass.
- **D-15:** Record the original backup's path and checksum after attempt 1; verify the same file exists with the same checksum after attempt 6. Also confirm the original backup matches the pre-upgrade source database.
- **D-16:** The check stops at the backup assertions; it does not remove the blocker and re-run a successful upgrade.

### Claude's Discretion
- The concrete migration blocker and how the older-schema database is produced (D-11, D-12), within the no-product-switch rule.
- Exact step names, helper structure in `tests/harness/`, and the log-meaning matchers.
- How the pre-fix throwaway image is built (e.g. `FROM` the audited image with the pre-fix module swapped in, following the Phase 82 recipe pattern), as long as D-02's reproducibility record is complete.

### Deferred Ideas (OUT OF SCOPE)
- Draft-PR evidence that GitHub's gate rejects a pre-fix build.
- Truncated-JSON state recovery on the built image.
- Successful re-upgrade after the blocker is removed.
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|------------------|
| SMOKE-01 | Built-image CI check restarts with a non-object state file; container comes back healthy | "SMOKE-01 recipe": state path, injection via created-container `docker cp`, observed warning text, state rewrite timing, second-restart behavior |
| SMOKE-02 | Built-image CI check shows repeated failed upgrades leave bounded backups, original present | "SMOKE-02 recipe": v9 staging script, leftover-`lifetime_stats_v10` blocker, exit code 3, backup naming, observed 4-file result |
| SMOKE-03 | Each demonstration fails when the corresponding fix is absent | "SMOKE-03": fixing commits, minimal patches, throwaway-image recipe, observed failures on both pre-fix images |
</phase_requirements>

## Summary

Everything the phase needs already exists in the product, and no product change is required. The image is run with its real ENTRYPOINT (`/entrypoint.sh` -> `setpriv` -> `python -m triggarr`, cwd `/app`). State lives at `/config/state.json`, the database at `/config/triggarr.db`. All of this was verified empirically by building the image and running the exact experiments the new steps will perform. [VERIFIED: local docker run, 2026-11-30]

SMOKE-01 works exactly as D-10 describes on the fixed image: for `[]`, the container is healthy, logs one `State file /config/state.json held a list where a JSON object was expected; ...A copy was kept at /config/state.json.corrupt for diagnosis.` warning, rewrites `state.json` as an object within about 2 seconds (the first search cycle saves it), and a second start logs no such warning. On the pre-fix state module the same start crashes in about 1 second with `AttributeError: 'list' object has no attribute 'get'` (`'int'` for `42`, `'NoneType'` for `null`) and exit code 3. This matters for harness design: the existing `wait_for_http_health` would burn its full timeout on a crashed container, so the new step needs a "healthy or exited" wait that fails fast with a recovery-specific reason.

SMOKE-02 has a clean, genuine, no-switch blocker: a database at schema v9 whose `lifetime_stats` table is not in the exact v9 shape, plus a leftover `lifetime_stats_v10` table. Migration v10's own safety guard (`_v10_resolve_leftover_lifetime_stats`) refuses with `MigrationRecoveryError`, rolls back, and the container exits with code 3 (uvicorn "Application startup failed") with no restart policy. The backup is written before the failure, the source database stays byte-identical, and each attempt takes roughly 1 second. Six attempts on the fixed image left exactly `triggarr.v9-backup` plus 3 timestamped copies; the same six attempts on an image with pruning neutralized left 6 files (original plus 5). [VERIFIED: local docker run]

**Primary recommendation:** add two module-level steps to `tests/harness/image_smoke.py` (`_step_f_state_recovery`, `_step_g_failed_upgrade_backups`) called from `_run` before the log-hygiene step; add small pure argv builders and helpers to `stack.py`; stage the v9 blocker with a `python -c` helper run from the image itself; prove the pre-fix failures with two `COPY`-one-file throwaway images built `FROM` the same image; pin wiring in a new `tests/test_image_smoke_recovery.py`. Touch nothing under `.github/**` or the required-check guard tests.

## Architectural Responsibility Map

| Capability | Primary Tier | Secondary Tier | Rationale |
|------------|-------------|----------------|-----------|
| Corrupt-state recovery | API / Backend (`triggarr/state.py` at lifespan start) | Database / Storage (`/config` volume file) | Already implemented (Phase 87); phase only observes it |
| Bounded upgrade backups | Database / Storage (`triggarr/db.py` `run_migrations`) | — | Already implemented (Phase 88); phase only observes it |
| Fault injection and assertions | CI harness (host-side Python driving Docker CLI) | Docker volume | Faults must come from outside the container through the volume, as a real user/operator would produce them |
| Evidence of "fails without fix" | Local developer machine (throwaway image) | Docs + phase folder | D-01/D-03: never in CI, never pushed |

## Standard Stack

No new libraries. The harness is stdlib plus loguru, already in the dev environment. [VERIFIED: tests/harness/*.py imports]

### Core
| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Docker CLI via `stack.run_docker` | CI: ubuntu-latest; local 29.9.3 | Start/stop/inspect containers, volumes, `docker cp` | Existing single choke point (list argv, `shell=False`) |
| `tests/harness/stack.py` | in repo | argv builders, session teardown, waits | Reuse; extend with small pure helpers |
| `tests/harness/checks.py` | in repo | `complete_setup`, `login`, `check_dashboard`, `SmokeCheckError` | Reuse for admin login |
| loguru | locked in `uv.lock` | Driver output | CLAUDE.md: never print/logging |
| pytest (+ asyncio_mode=auto) | locked | wiring and unit tests | Existing |

### Alternatives Considered
| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| In-image `python -c` staging of the v9 DB | Build the DB on the host with the repo's code, `docker cp` it in | Host build uses the repo's code, not the shipped image's own migrations and SQLite; in-image staging is more faithful and needs no host aiosqlite |
| Leftover `lifetime_stats_v10` blocker | A CREATE VIEW collision | Verified NOT viable: `CREATE TABLE IF NOT EXISTS grab_ownership` silently succeeds when a view of that name exists [VERIFIED: sqlite3 local] |
| New container per failed attempt | `docker start` the same exited container | New container per attempt gives clean per-attempt logs; the same-volume requirement (D-07) is unaffected |

**Installation:** none. No packages are added, so the Package Legitimacy Audit is not applicable. (`slopcheck` not run: no external package is recommended.)

## Architecture Patterns

### System Architecture Diagram

```
CI job image-smoke (unchanged wiring)
  python -m tests.harness.image_smoke run --image triggarr:ci-test ...
        |
   _run(): assert_image_identity -> A first-run -> B seeded -> C restart -> D static negative
        |
        +--> F  state-recovery   (new, x3 values: "[]", "42", "null"; own volume each)
        |       volume create -> seed triggarr.toml (docker create + cp + rm)
        |       start #1 (clean) -> wait health -> complete_setup (admin + password) -> stop+rm
        |       inject state.json bytes (docker create + cp + rm)           <-- the real fault
        |       start #2 -> wait "healthy OR exited" -> login -> dashboard
        |            asserts: warning(1, by meaning), no Traceback, state.json is an object,
        |                     state.json.corrupt sha256 == injected bytes sha256
        |       stop+rm -> start #3 -> healthy, warning count == 0, .corrupt unchanged -> stop+rm
        |
        +--> G  failed-upgrade-backups (new, own volume)
        |       volume create -> seed triggarr.toml
        |       stage v9 DB + blocker via `docker run --rm --user 0 --entrypoint python IMAGE -c SCRIPT`
        |       record sha256(triggarr.db) = SRC
        |       attempt n=1..6: start (no network, no published port) -> wait_for_exit -> logs
        |            asserts: exit != 0; logs match "Migration v10 failed and was rolled back"
        |                     and "lifetime_stats_v10"; new backup NAME appeared vs listing before
        |       after 1: canonical v9-backup exists, sha256 == SRC; record ORIG_SHA
        |       after 6: listing == canonical + the 3 newest-created timestamped names,
        |                canonical sha256 == ORIG_SHA == SRC; triggarr.db sha256 == SRC
        |
        +--> E  log hygiene (existing; now also scans F/G logs via collected_logs)
        v
   exit 0 / 1  ->  job result  ->  `CI ready` (already requires image-smoke; unchanged)
```

### Recommended Project Structure
```
tests/harness/image_smoke.py   # + _step_f_*, _step_g_* and their matchers; _run wiring
tests/harness/stack.py         # + pure builders/helpers (volume helper run args, wait_for_health_or_exit,
                               #   seed_volume dest_name kwarg, list/hash helpers)
tests/test_image_smoke_recovery.py   # NEW: wiring + matcher + argv-builder tests, no Docker
docs/ci-negative-demonstrations.md   # + Recipe 6 (state), Recipe 7 (backups); update "When to repeat"
.planning/phases/92-.../92-DEMONSTRATIONS.md + logs/ + prefix-*.patch   # durable evidence
```

### Pattern 1: Helper container for volume work (no host mounts)
**What:** `docker run --rm --label <session> --user 0 -v <volume>:/config --entrypoint python <image> -c <script>` for staging, and `--entrypoint sh|ls|sha256sum` for reads. The script is passed as an argv element, so there is no host path mount and no shell string. Build the argv in a pure function in `stack.py` and unit-test it like `triggarr_run_args` (no `--privileged`, only the named volume mounted, list of str).
**When to use:** staging the v9 DB; listing `/config`; hashing files of an exited-container volume (cannot `docker exec` into an exited container).
**Why not `exec_in`:** between failed attempts the container is exited. A helper `docker run --rm` on the same volume is the only way to inspect it. [VERIFIED: local]

### Pattern 2: Stage a genuine v9 database with the image's own migrations
```python
# Runs INSIDE the image (python -c). Source: triggarr/db.py MIGRATIONS/init_db, verified locally.
import asyncio
from pathlib import Path
import aiosqlite
from triggarr import db as d

DB = Path("/config/triggarr.db")

async def main() -> None:
    for version in [v for v in d.MIGRATIONS if v >= 10]:   # stop below the migration under test
        del d.MIGRATIONS[version]                           # (robust if a v11 is ever added)
    c = await aiosqlite.connect(DB)
    await c.execute("PRAGMA journal_mode=WAL")              # so the app's own WAL pragma is a no-op
    await d.init_db(c, DB)
    assert await d.get_schema_version(c) == 9
    await c.execute("INSERT INTO search_history (timestamp, app, queue_type, item_name, outcome, instance_id) "
                    "VALUES ('2026-01-01T00:00:00Z','Radarr','missing','Sentinel','grabbed','ci-stub')")
    await c.execute("CREATE TABLE lifetime_stats_v10 (x INTEGER)")        # leftover from an "interrupted upgrade"
    await c.execute("ALTER TABLE lifetime_stats ADD COLUMN extra TEXT")   # live table no longer the exact v9 shape
    await c.commit()
    await c.close()
    Path("/config/triggarr.v0-backup").unlink(missing_ok=True)  # init_db on a fresh file writes a v0 backup

asyncio.run(main())
```
Notes: `init_db` of an empty file writes `triggarr.v0-backup`; remove it so the listing contains only the v9 family (it never matches the `.v9-backup` names, but keep the volume clean). Setting WAL in the helper means the app's `PRAGMA journal_mode=WAL` does not rewrite the file header, so the database file stayed byte-identical across all attempts and equal to the backup (verified: identical sha256 for `triggarr.db` and every backup). If the planner prefers not to depend on that, compare logically instead (schema_version==9 and no `instance_stable_id` column via an `immutable=1` read-only URI).

### Pattern 3: Per-attempt backup-name diffing (D-14)
```python
before = set(backup_names(listing_before))      # names matching r"triggarr\.v9-backup(-\d{8}T\d{12}Z)?"
...run attempt...
created = set(backup_names(listing_after)) - before
if not created: raise SmokeCheckError("upgrade-backup-missing", f"attempt {n}: no new backup file")
```
Attempt 1 must create exactly the canonical name; attempts 2-6 each create exactly one timestamped name. Track created names in order; after attempt 6 the expected set is `{canonical} | created_names[-3:]`. Pruning removes the older two timestamped copies during attempts 5 and 6, so diffing names (not counts) is what the decision requires. [VERIFIED: local run; attempt 6 log shows "Removed old retry backup ...; keeping the original backup and the 3 most recent"]

### Anti-Patterns to Avoid
- **Waiting for HTTP health on a container that already crashed:** pre-fix state recovery exits in about 1 second with code 3. Use a loop that returns on health OK, and raises `SmokeCheckError("state-recovery-crash", ...)` with the exit code and an `AttributeError`/`Traceback` excerpt as soon as `State.Running` is false.
- **Calling `stack.start_triggarr` for the upgrade attempts:** it calls `docker port` immediately after `docker run -d`. A container that dies fast can make that return empty and raise `IndexError`. For attempts, add a builder variant without `-p` (e.g. `publish_port=False`) or catch it. The existing firstrun step tolerates this only because python startup takes about 1 second; do not rely on timing.
- **Counting backups instead of diffing names:** once the cap is reached the count is constant (D-14).
- **Treating "container exited non-zero" as success for SMOKE-02:** attempt assertions must also require the migration-failure log line and the new backup, so an unrelated crash (bad config, image identity) cannot pass.
- **Mutating product code or adding an env switch to force the failure:** forbidden by D-11.
- **Putting a pre-fix implementation in the harness:** forbidden by D-03.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Starting/removing containers and volumes | New subprocess code | `stack.run_docker`, `HarnessSession.record/teardown`, `create_volume`, `stop_and_remove` | Exact-name teardown and no-shell guarantees are tested in `test_ci_harness_stack.py` |
| Admin setup and login | New HTTP code | `checks.complete_setup`, `checks.login`, `checks.check_dashboard`, `checks.check_setup_closed` | Already cookie/redirect-correct |
| Seeding a file into a volume | Host bind mounts | `stack.seed_volume` pattern (`docker container create` + `docker cp` + `docker rm`), generalized with a `dest_name` kwarg defaulting to `triggarr.toml` | Same technique is proven in CI; keeps "no host path mounts" invariant |
| Named failures | Bare asserts | `checks.SmokeCheckError(reason, detail)` | `_run` already maps it to exit 1 and dumps redacted logs |
| Creating a failing migration | A test-only env flag or product edit | The product's own v10 leftover-table guard | D-11 |

## Runtime State Inventory

Not a rename/refactor/migration phase. Omitted. (The phase creates only session-labelled throwaway volumes/containers that `HarnessSession.teardown` removes; nothing persists.)

## SMOKE-01 findings (state recovery)

- **Path:** `get_state_path()` is `get_config_dir() / "state.json"`; in the image `/config/state.json` (`TRIGGARR_CONFIG_DIR` default `/config`). Set-aside copy is `/config/state.json.corrupt` (single fixed name, overwritten, `shutil.copy2` + `os.replace`). [VERIFIED: triggarr/state.py:28-36, 252-269; local run]
- **Injection:** write the exact bytes (no trailing newline) to a host temp file, then `docker container create -v VOL:/config IMAGE` -> `docker cp file NAME:/config/state.json` -> `docker rm NAME`. The entrypoint's `chown -R $PUID:$PGID /config` fixes ownership at next start (`CHOWN` is in `CAP_ADD`). [VERIFIED: local run]
- **Where a state file exists:** a fresh volume has no `state.json`. A clean first start (with the seeded fixture config) writes it about 2 seconds after start (first search cycle, even though the arr host is unreachable). Therefore the order is: start #1 (clean) -> setup -> graceful stop -> inject -> start #2.
- **Arr stub not needed:** with `network=None` and the fixture's `http://arr-stub:9696`, startup logs `Radarr: Connection refused` / `Connection failed -- will retry` warnings and still serves `/health` within a few seconds. These ConnectError warnings are noise, not tracebacks. Using the stub is optional; skipping it avoids a network and a second container per run. [VERIFIED: local run]
- **Admin login:** the fixture has no `[auth]` table, so `/setup` is open. `checks.complete_setup(base, user, pw)` on start #1 persists the account into `triggarr.toml`; after restart `checks.check_setup_closed` + `checks.login` + `checks.check_dashboard` work as in step C. The disposable password must be appended to `secret_values` so hygiene and dump redaction cover it (reuse the run's `disposable_password`).
- **Observed fixed-image warning (one line per start):** `WARNING  State file /config/state.json held a list where a JSON object was expected; queue progress and last-run times were reset to defaults (search history is unaffected). A copy was kept at /config/state.json.corrupt for diagnosis.` The kind word is `a list` / `a number` / `null` (`_describe_json_kind`). Match by meaning: line contains `State file` and `JSON object was expected` and `reset to defaults`; count lines == 1 on start #2, == 0 on start #3. Do not pin the kind word or full wording. [VERIFIED: state.py:245-293]
- **"No recovery-related traceback":** assert `"Traceback"` not in the container logs (healthy runs contain none) and none of `AttributeError`/`TypeError`.
- **Recovered state:** poll (up to about 30 s) until `exec_in(name, ["cat", "/config/state.json"])` parses with `json.loads` to a `dict`; it is rewritten by the first cycle, not at health time. Polling avoids a race.
- **Exact set-aside bytes:** compare `sha256sum /config/state.json.corrupt` (via `exec_in`, default root user can read 0600/0644 files) to `hashlib.sha256(injected).hexdigest()`.
- **Second restart:** `stop_and_remove` (graceful, state saved as an object) then start #3; the file is an object, so no warning appears. `.corrupt` stays unchanged (hash identical).
- **Cost:** about 25-30 s per value (3 starts), about 90 s for three values. [ASSUMED: extrapolated from local timings; CI VM will differ]

## SMOKE-02 findings (failed upgrade backups)

- **Naming:** `db_path.with_suffix(".v{current}-backup")` -> `/config/triggarr.v9-backup` (canonical, never overwritten). Retry backups: `/config/triggarr.v9-backup-%Y%m%dT%H%M%S%fZ` (UTC, microseconds) written via `.partial` then renamed. Cap `_MAX_RETAINED_TIMESTAMPED_BACKUPS = 3`; a pre-copy prune keeps N-1 and a post-copy prune enforces N; ordering is by the embedded stamp, never mtime. [VERIFIED: triggarr/db.py:111-130, 183-246, 322-373]
- **Timestamp collisions:** attempts were about 1.0-1.4 s apart (distinct stamps in every run); microsecond resolution plus container start overhead makes a collision effectively impossible. If the attempt loop ever got faster than a microsecond, `copy2`+`replace` would overwrite and the "new name" assertion would fail loudly, not pass silently. [VERIFIED: local, 2 runs]
- **Failure mode:** `v10` runs in `_apply_atomic_migration` (`BEGIN IMMEDIATE`). `_migrate_v10` creates tables with `IF NOT EXISTS`, then `_v10_resolve_leftover_lifetime_stats` finds `lifetime_stats_v10` plus a `lifetime_stats` whose columns differ from the v9 set and raises `MigrationRecoveryError`. The transaction rolls back (including the new tables and ALTER), the runner logs one ERROR `Migration v10 failed and was rolled back; schema remains at the previous version (MigrationRecoveryError: lifetime_stats_v10 exists but lifetime_stats is missing or not in the expected shape; ...) restore from /config/triggarr.v9-backup if recovery is needed`, and the exception propagates through the FastAPI lifespan: uvicorn prints a traceback plus `Application startup failed. Exiting.` and the container exits **3**. Compose/`docker run` here has `RestartPolicy=no`, so each attempt is an explicit new run. [VERIFIED: local, `docker inspect` exit=3, restartpolicy=no]
- **Source DB untouched:** `sha256(triggarr.db)` equaled `sha256(triggarr.v9-backup)` and every timestamped backup after all six attempts, and equaled the pre-attempt hash. The mtime is also preserved in backups by `copy2`. [VERIFIED: local]
- **Assertions per attempt:** `wait_for_exit(name, ~60)` returns nonzero; logs match regex `Migration v10 failed and was rolled back` AND `lifetime_stats_v10` (the blocker named by meaning); logs contain `Database backed up to` (and for attempts 2-6 `earlier backup preserved at`); a new file name appears. Distinct reasons recommended: `upgrade-exit-zero`, `upgrade-wrong-failure`, `upgrade-backup-missing`, `upgrade-backup-cap`, `upgrade-original-changed`, `upgrade-original-mismatch`.
- **D-15 original-vs-source check:** hash `triggarr.db` before attempt 1 (SRC). After attempt 1 hash `triggarr.v9-backup` and require == SRC. After attempt 6 require the canonical file still exists with the same hash, and `triggarr.db` still hashes to SRC (so the schema is unchanged; optionally also read `schema_version == 9`).
- **Fixed vs pre-fix, observed:** fixed image after 6 attempts: `triggarr.v9-backup` + 3 timestamped. Pre-fix (pruning neutralized): `triggarr.v9-backup` + 5 timestamped = 6 files, so the `upgrade-backup-cap` assertion (expected 4) fails for the intended reason while every other assertion still passes. [VERIFIED: local]
- **Cost:** staging about 3 s plus 6 attempts of about 1-2 s each; under 30 s total locally. [VERIFIED locally; CI ASSUMED similar]
- **Network:** run attempts with `network=None`; arr connection failure is only a warning and occurs before the DB step.

## SMOKE-03 findings (fails without the fix)

| Fix | Introducing commit(s) | Minimal pre-fix patch against current HEAD |
|-----|----------------------|--------------------------------------------|
| Phase 87 non-object state recovery (CONSIST-03) | `ead84cb1` `fix(87-03): recover from a non-object state file instead of crashing`; set-aside copy `921dff94` | Delete the 3-line guard in `triggarr/state.py` `load_state`: `if not isinstance(data, dict): return _recover_from_bad_state_file(resolved_state_path, _describe_json_kind(data))` (and its trailing blank line). Leave the helpers and the JSON-decode path; they are used by other cases |
| Phase 88 bounded backups (BKUP-01/02) | `4f646134` `feat(88-01): cap timestamped upgrade backups...`; hardened by `5519addc`, `6e94aaea`, `579d734e`, `54c67a12` | Insert `return` as the first statement after the docstring of `_prune_timestamped_backups` in `triggarr/db.py` (neutralizes both the pre-copy and post-copy prune calls) |

- **Where code runs in the image:** `WORKDIR /app`, `COPY triggarr/ triggarr/`, and `pip install --no-deps .`. `python -m triggarr` starts with cwd `/app` first on `sys.path`, so `/app/triggarr/*.py` is what executes (tracebacks show `/app/triggarr/state.py`, `/app/triggarr/db.py`); a second copy exists in `/usr/local/lib/python3.13/site-packages/triggarr` but is shadowed. Swap the `/app/triggarr/...` file. Prove it with the traceback path or `docker run --rm --entrypoint python IMAGE -c "import triggarr; print(triggarr.__file__)"` (prints `/app/triggarr/__init__.py`). [VERIFIED: local]
- **Throwaway image recipe (Phase 82 style):**
  1. Verify/identify the fixed image: `docker image inspect IMAGE --format '{{.Id}}'`; write it to a file for `--expected-image-id-file`. Record the source revision and `org.opencontainers.image.revision` label.
  2. Scratch dir outside the repo: `git show <REV>:triggarr/state.py > state.py` and apply the recorded patch (keep the patch file in the phase folder); same for `db.py`.
  3. Dockerfile: `FROM IMAGE` / `COPY state.py /app/triggarr/state.py` (COPY only, no RUN, same as Phase 82). `docker build -t triggarr-demo:prefix-87 .` (worked locally in under 2 s).
  4. File-manifest proof: `docker run --rm --entrypoint sh IMAGE -c 'find /app -type f -exec sha256sum {} + | sort -k2'` for both images and diff: exactly one file differs.
  5. Write the pre-fix image ID to its own id file and run `python -m tests.harness.image_smoke run --image triggarr-demo:prefix-87 --expected-image-id-file ID_FILE`. Steps A-E pass (same code) and the new step fails; record exit code and stderr (`SMOKE FAILED [...]` plus the redacted container log tail).
  6. Cleanup: `docker rmi` both demo tags and remove the scratch dir. Never pushed.
- **Observed pre-fix failure (87):** all three values: container exits 3, log ends with `AttributeError: 'list' object has no attribute 'get'` / `'int'` / `'NoneType'` and `Application startup failed. Exiting.` Expected harness result: the new step fails with its crash reason (not health-timeout, not setup-failed), so the demonstration shows the intended defect. [VERIFIED: local, pre-fix image run directly]
- **Observed pre-fix failure (88):** 6 files remain, assertion for cap fails (see above). [VERIFIED: local]
- **Failure propagation (D-08, recorded local demonstration):** run the driver against a pre-fix image and record exit code 1 and `SMOKE FAILED` line; this doubles as the propagation demo. A cheap second one is the permanent unit test below.

## Wiring test (D-08)

- **No existing test imports `image_smoke`.** CI wiring is covered by `tests/test_github_workflows.py::test_image_smoke_runs_harness_and_rehearsal` (checks the command string) and `tests/test_ci_gate.py` / `tests/test_required_jobs_no_skip.py` (guard that `CI ready` requires `image-smoke`). These are guard tests and are not edited.
- **New file `tests/test_image_smoke_recovery.py`** (non-sensitive, outside `.github/**`):
  - Import `tests.harness.image_smoke as image_smoke`. Monkeypatch `image_smoke.stack.assert_image_identity` to a no-op and every existing step (`_step_a_first_run`, `_step_b_seeded_run` -> return `("n","v","a","http://x")`, `_step_c_restart` -> `("a2","http://x")`, `_step_d_missing_static_asset`, `_step_e_log_hygiene`) to recorders; monkeypatch `_step_f_state_recovery` / `_step_g_failed_upgrade_backups` to recorders; call `image_smoke._run("img", id_file)` (write the id file in `tmp_path`). `HarnessSession.teardown` with an empty `created` list runs no Docker. Assert both recovery steps were called, and order F and G before E.
  - Parametrize: make F raise `checks.SmokeCheckError("state-recovery", "x")` then G raise it; assert `_run(...) == 1`, and `image_smoke.main(["run", "--image", "img", "--expected-image-id-file", str(id_file)]) == 1`. Also a non-`SmokeCheckError` exception returns 1 (existing top-level boundary).
  - Pure-function tests for the new matchers (warning-by-meaning, backup-name regex, expected-final-set computation) and the new `stack.py` argv builders (list of str, no `--privileged`, only the named volume mounted, `--entrypoint` placement before the image). Add `seed_volume(dest_name=...)` and `wait_for_health_or_exit` tests beside the existing ones in `tests/test_ci_harness_stack.py` style (stubbed `run_docker`).
- The step functions must be module-level names looked up at call time inside `_run` (as existing steps are), otherwise monkeypatching cannot intercept them.

## Common Pitfalls

### Pitfall 1: Health wait masks the crash
**What goes wrong:** pre-fix start exits in about 1 s; `wait_for_http_health(…, 90)` loops 90 s then reports `health-timeout`, which looks like a setup problem, violating D-02's "expected recovery defect".
**How to avoid:** new `wait_for_health_or_exit` (poll `check_health`; each iteration also `docker inspect {{.State.Running}}`; if stopped, raise a recovery-specific `SmokeCheckError` including exit code and a log excerpt).

### Pitfall 2: Race in `published_port` on fast-exiting containers
**What goes wrong:** `docker port` on an already-exited container returns nothing -> `IndexError` -> reported as `unexpected-error`.
**How to avoid:** for SMOKE-02 attempts start without `-p` (no port needed). For SMOKE-01 the container must stay up when fixed; on the pre-fix path catch the failure and convert to the crash reason.

### Pitfall 3: State not yet rewritten when asserted
**What goes wrong:** health is OK before the first cycle saves `state.json`; reading it immediately may still show `[]`.
**How to avoid:** poll for an object (about 30 s ceiling). Likewise a second restart before the rewrite would warn again; the graceful `docker stop --time 90` also saves state.

### Pitfall 4: Backup equality broken by WAL header rewrite
**What goes wrong:** if staging leaves the DB in rollback-journal mode, the app's `PRAGMA journal_mode=WAL` rewrites a header byte in the main file, making the backup and the staged file differ by bytes although logically identical.
**How to avoid:** `PRAGMA journal_mode=WAL` in the staging script (verified byte-identical afterward), or compare logically.

### Pitfall 5: Staging deletes only migration 10
**What goes wrong:** a future v11 would run during staging and produce a v11 DB, silently changing what is tested.
**How to avoid:** delete every migration key >= 10 and `assert get_schema_version == 9` in the staging script; derive the expected canonical name from the asserted version (`triggarr.v9-backup`).

### Pitfall 6: Secrets in new container logs
**What goes wrong:** SMOKE-01 sets up a real admin password; logs from the new containers must be covered by hygiene and failure redaction.
**How to avoid:** store each new container's logs in `collected_logs[role]` before removal and append the password to `secret_values`; run F/G before `_step_e_log_hygiene`.

### Pitfall 7: Pre-fix demo accidentally tests a build error
**What goes wrong:** a Dockerfile typo or wrong path yields a failure unrelated to the defect.
**How to avoid:** manifest diff proves exactly one file changed; control run of the fixed image passes with the same command; record the `AttributeError` / backup list as the observed failure.

### Pitfall 8: Unintended coupling to the wording of the v10 guard
**What goes wrong:** the blocker is v10's own guard; if v10 is rewritten or collapsed into a later migration the blocker stops applying.
**How to avoid:** the check fails loudly (`upgrade-wrong-failure`), which is acceptable; document in the step docstring that the blocker is the v10 leftover-table guard and the demonstration must be repeated if v10 or the migration runner changes.

## Code Examples

### Healthy-or-exited wait (sketch for `stack.py`)
```python
def wait_for_health_or_exit(name: str, base: str, timeout: float, *, poll_interval: float = 1.0) -> None:
    deadline = time.monotonic() + timeout
    last: Exception | None = None
    while time.monotonic() < deadline:
        try:
            checks.check_health(base)
            return
        except (SmokeCheckError, OSError) as exc:
            last = exc
        running = run_docker(["docker", "inspect", name, "--format", "{{.State.Running}}"], check=False)
        if running.stdout.strip() == "false":
            code = run_docker(["docker", "inspect", name, "--format", "{{.State.ExitCode}}"]).stdout.strip()
            raise SmokeCheckError("container-exited", f"{name} exited with code {code} before becoming healthy")
        time.sleep(poll_interval)
    raise SmokeCheckError("health-timeout", f"did not become healthy within {timeout}s: {last}")
```
The step can catch `container-exited` and re-raise as `state-recovery` with the log tail (redacted by `_dump_logs`).

### Meaning matchers
```python
_RECOVERY_WARNING = re.compile(r"State file \S+ held .+ where a JSON object was expected")
_MIGRATION_FAILURE = re.compile(r"Migration v10 failed and was rolled back")
_BACKUP_NAME = re.compile(r"triggarr\.v9-backup(?:-[0-9]{8}T[0-9]{12}Z)?")
```

### Existing negative pattern to mirror
`image_smoke._step_d_missing_static_asset` + `checks.expect_failure` (shape: log "[smoke] step X: ...", raise `SmokeCheckError(reason, detail)`; never print).

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Non-object `state.json` crashed startup with `AttributeError` | Reset to defaults, one warning, one set-aside copy | Phase 87 (`ead84cb1`, `921dff94`) | Step F observes this |
| One new timestamped backup per failed attempt, unbounded | Canonical + 3 newest | Phase 88 (`4f646134` et al.) | Step G observes this |

## Assumptions Log

| # | Claim | Section | Risk if Wrong |
|---|-------|---------|---------------|
| A1 | CI runner timings are close to local (3 starts x 3 values about 90 s; step G under 30 s) | SMOKE-01/02 cost | Low: existing smoke job is 19 s of a 15-minute timeout; even 5x slower fits |
| A2 | `ubuntu-latest` Docker allows `docker cp` into a created container with a named volume (same technique as existing `seed_volume`) | Pattern, SMOKE-01 | Low: already used in CI by step B |
| A3 | `docker run --rm --user 0 --entrypoint python IMAGE -c SCRIPT` is acceptable under the harness's "no privileged / no host mount / no entrypoint override for the app under test" invariants (the stub already overrides the entrypoint) | Pattern 1 | Low-medium: a structure test (`test_triggarr_run_args_never_has_entrypoint_or_privileged`) applies only to `triggarr_run_args`; keep helper builder separate |

All other claims were verified by running the experiments locally on 2026-11-30.

## Open Questions (RESOLVED)

1. **Should the v9 staging script live as a string constant or a fixture file?**
   - Known: it must travel as `python -c` argv (no host mount). A file under `tests/harness/fixtures/` read at runtime and passed as the argument keeps it lintable.
   - Recommendation: fixture file `tests/harness/fixtures/stage_v9_blocked_db.py`, read by the step; lint with ruff like the rest.

   **RESOLVED:** fixture file. The staging script is the static repository file `tests/harness/fixtures/stage_v9_blocked_db.py`. The failed-upgrade step reads it as text and passes it as the single `python -c` argument to a helper container (no host mount); it is linted with the rest of `tests/`. Plan 92-03 Task 1 creates the file and its tests; plan 92-03 Task 2 (step 2 of the step body) delivers it to the helper container.
2. **Where to log the durable evidence?**
   - Recommendation: `92-DEMONSTRATIONS.md` (mirrors `82-DEMONSTRATIONS.md`) plus raw logs in a `logs/` subfolder of this phase folder; recipes 6 and 7 in the docs link to them (D-04). Planning commits ride in the phase PR (no docs-only PR).

   **RESOLVED:** `92-DEMONSTRATIONS.md` in this phase folder, with the raw logs in its `logs/` subfolder and the two patch files (`prefix-87-state.patch`, `prefix-88-db.patch`) beside it. Recipes 6 and 7 in `docs/ci-negative-demonstrations.md` link to that record (D-04), and the evidence commits ride in the phase pull request. Plan 92-04 Task 1 captures the logs and patches; plan 92-04 Task 2 writes the record and the recipes.

## Environment Availability

| Dependency | Required By | Available | Version | Fallback |
|------------|------------|-----------|---------|----------|
| Docker CLI + daemon | harness run and local demos | yes | 29.9.3 (Desktop) | none needed; CI has Docker on ubuntu-latest |
| `uv` | `uv run pytest` | yes | /opt/homebrew/bin/uv | — |
| Network for `docker build` | rebuilding the fixed image locally | yes (cached layers built in about 7 s) | — | use the `audited-image` artifact tarball per Phase 82 recipes |
| `gh` | reading CI timings | yes | — | — |
| `patch`/`git apply` | applying recorded patches | git yes | — | python one-liner (used here) |

No blocking gaps.

## Validation Architecture

### Test Framework
| Property | Value |
|----------|-------|
| Framework | pytest + pytest-asyncio (asyncio_mode=auto) |
| Config file | `pyproject.toml` |
| Quick run command | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py -x -q` |
| Full suite command | `uv run pytest tests/ -x -q` and `uv run ruff check triggarr/ tests/` |
| Built-image run (needs Docker) | `docker build -t triggarr:local . && docker image inspect triggarr:local --format '{{.Id}}' > <scratch>/id.txt && uv run python -m tests.harness.image_smoke run --image triggarr:local --expected-image-id-file <scratch>/id.txt` (see 92-VALIDATION.md for the scratch placeholder) |

### Phase Requirements -> Test Map
| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| SMOKE-01 | `_run` calls the state-recovery step; failure -> exit 1 | unit (no Docker) | `uv run pytest tests/test_image_smoke_recovery.py -x -q -k "state or wiring"` | Wave 0 |
| SMOKE-01 | warning/crash matchers, `wait_for_health_or_exit`, `seed_volume(dest_name)` | unit | `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py -x -q` | Wave 0 |
| SMOKE-01 | real image recovers from `[]`, `42`, `null` | integration (Docker, same as CI) | built-image command above | CI `image-smoke` |
| SMOKE-02 | `_run` calls the backup step; failure -> exit 1 | unit | `uv run pytest tests/test_image_smoke_recovery.py -x -q -k "backup or wiring"` | Wave 0 |
| SMOKE-02 | final-set computation (original + last 3 created), name regex | unit | same file | Wave 0 |
| SMOKE-02 | real image: 6 failed attempts -> 4 backups, original checksum unchanged | integration (Docker) | built-image command above | CI `image-smoke` |
| SMOKE-03 | fails without the Phase 87 fix | recorded local demo | Recipe 6 (pre-fix-87 image, same driver command; expect exit 1, `SMOKE FAILED`) | Wave: docs + evidence |
| SMOKE-03 | fails without the Phase 88 fix | recorded local demo | Recipe 7 (pre-fix-88 image; expect cap-assertion failure) | Wave: docs + evidence |
| D-08 | failure propagates to non-zero exit | unit + recorded local run | `uv run pytest tests/test_image_smoke_recovery.py -x -q` | Wave 0 |
| Guard (unchanged) | `CI ready` requires `image-smoke`; command string present | existing | `uv run pytest tests/test_required_jobs_no_skip.py tests/test_ci_gate.py tests/test_github_workflows.py -x -q` | yes |

### Sampling Rate
- **Per task commit:** `uv run pytest tests/test_image_smoke_recovery.py tests/test_ci_harness_stack.py tests/test_ci_harness.py -x -q` and `uv run ruff check tests/`
- **Per wave merge:** `uv run pytest tests/ -x -q`; built-image run once when step bodies change
- **Phase gate:** full suite green, ruff clean, one local built-image run green, both pre-fix demonstrations recorded with exit codes/logs, `git diff --stat` shows no change under `.github/**`, `tests/test_required_jobs_no_skip.py` or `tests/test_ci_gate.py`

### Wave 0 Gaps
- [ ] `tests/test_image_smoke_recovery.py`: wiring, propagation, matcher and builder tests
- [ ] `tests/harness/fixtures/stage_v9_blocked_db.py` (or constant): staging script
- [ ] `stack.py` additions: helper-run argv builder, `wait_for_health_or_exit`, `seed_volume(dest_name)`, volume read helpers
- [ ] Framework install: none

## Security Domain

### Applicable ASVS Categories

| ASVS Category | Applies | Standard Control |
|---------------|---------|-----------------|
| V2 Authentication | yes (harness creates a throwaway admin) | Per-run `secrets.token_urlsafe` password, never written to disk; reuse `disposable_password` |
| V3 Session Management | no (reuses existing `checks.login`) | — |
| V4 Access Control | no | — |
| V5 Input Validation | partially (docker argv) | List argv, `shell=False` via `run_docker`; fixed constants only; no user-supplied strings |
| V6 Cryptography | no (sha256 for equality only, `hashlib`) | — |

### Known Threat Patterns for this stack

| Pattern | STRIDE | Standard Mitigation |
|---------|--------|---------------------|
| Secret leaks into CI logs | Information disclosure | Add new container logs to `collected_logs`; keep `_dump_logs` redaction; never log passwords; failure details name state/paths/hashes only |
| Shell injection via docker argv | Tampering | Only `run_docker` with list argv; staging script passed as one argv element |
| Leaked containers/volumes | Denial of service (runner) | Every created resource is recorded on the session (`create_volume`, `start_*`, seed/helper containers named via `session.name` and recorded); `--rm` for read-only helpers; teardown in `finally` |
| Pre-fix image escaping into a registry | Tampering/Spoofing | Demonstration images tagged `triggarr-demo:*`, never `docker push`ed, removed after capture (D-01) |
| Dumping state/DB contents into logs | Information disclosure | Log hashes, file names and counts only, never file contents beyond the injected `[]`/`42`/`null` literals |

## Project Constraints (from CLAUDE.md)

- Python 3.11+, ruff (E, F, I, UP, B, SIM), line length 120; loguru only (no `print`/`logging`) in the driver; the staging script runs inside the container and may use `print`-free logic (a stdout line is optional; step D set the precedent for in-container snippets).
- `uv run pytest tests/ -x -q`, `uv run ruff check triggarr/ tests/`.
- SecretStr rules apply to product code, which this phase does not change.
- Feature branch, one PR per phase, no docs-only PR; docs and planning commits ride in the phase PR. Before push: offer `/deep-review`. After BM code review, run the paired read-only Codex pass; record the checkpoint per `docs/review-checkpoint-record.md`.
- This phase is planned not to touch `.github/**`, `tests/test_required_jobs_no_skip.py`, `tests/test_ci_gate.py` (review-classification-sensitive per `docs/review-classification-policy.md`). Classify the PR per that policy: it changes `tests/harness/**` (CI-driving code) and docs, so classify upward when in doubt.
- Planning files: follow `docs/PLANNING-FORMAT.md` before editing STATE/ROADMAP/REQUIREMENTS (status keywords: avoid "await"/"complete/done" in an in-review status). `.planning/` needs `git add -f` for new files.
- Evidence wording (D-08): "verified CI wiring and local failure propagation", never "observed GitHub rejection".

## Sources

### Primary (HIGH confidence)
- Local experiments, 2026-11-30, built image from HEAD `831702da` (Docker 29.9.3, SQLite 3.46.1, Python 3.13.18): staged v9 + blocker DB, 6 failed attempts on fixed and pruning-disabled images; state injection of `[]`, `42`, `null` on fixed and guard-removed images; `triggarr.__file__` and traceback paths.
- `triggarr/state.py` (28-36, 245-352), `triggarr/db.py` (68, 111-130, 183-246, 296-390, 550-760, 774-812), `triggarr/search/scheduler.py` (782-820), `triggarr/__main__.py`, `entrypoint.sh`, `Dockerfile`
- `tests/harness/image_smoke.py`, `stack.py`, `checks.py`, `tests/harness/fixtures/triggarr-ci.toml`, `tests/test_ci_harness_stack.py`
- `docs/ci-negative-demonstrations.md` (Recipes 1-5, ground rules, "When to repeat"), `.planning/phases/82-ci-tests-what-we-ship/82-DEMONSTRATIONS.md`
- `.github/workflows/ci.yml` (image-smoke job: 15 min timeout, smoke step 19 s in last run 46496795745; `CI ready` required set)
- git history: `ead84cb1`, `921dff94`, `4f646134`, `5519addc`, `6e94aaea`, `579d734e`, `54c67a12`

### Secondary / Tertiary
- None (no external documentation needed; all findings are first-party and reproduced).

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH (no new dependencies; existing harness)
- Architecture: HIGH (flows executed end-to-end locally)
- Pitfalls: HIGH (each pitfall was observed or is a direct consequence of observed behavior; Pitfall 8 is a forward-looking maintenance note)

**Research date:** 2026-11-30
**Valid until:** until `triggarr/db.py` migration v10/runner, `triggarr/state.py` `load_state`, or the image-smoke harness change (about 30 days otherwise)
