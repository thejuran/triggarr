"""Shipped-image startup smoke driver (CISHIP-01).

Runs every CISHIP-01 assertion -- health, setup/login, static assets, writable
config, persistence across a restart -- against the exact image under test,
started through its real ENTRYPOINT with no source mounts, plus the permanent
missing-static-asset negative (D-01, D-03, D-04). CI's image-smoke job (Plan
07) invokes this exact module against the audited publish-candidate image;
keeping the logic here means the positive run and the negative run share the
same check code.

Usage::

    python -m tests.harness.image_smoke run --image IMAGE --expected-image-id-file PATH

All driver output goes through loguru to stderr -- never the print builtin or
the stdlib logging module (CLAUDE.md). The one exception is a short Python
snippet that runs *inside* the container under test (reading
triggarr.web.routes.STATIC_DIR) and the staging script passed to a helper
container, not in this driver process.

The driver also proves that a state file holding valid JSON that is not an
object recovers on the shipped image (SMOKE-01), using its own volumes and
containers for each injected value, and that six failed upgrade attempts keep
the original backup plus the three newest retry backups (SMOKE-02).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NoReturn

from loguru import logger

from tests.harness import checks, stack

_HARNESS_DIR = Path(__file__).resolve().parent
_STUB_SCRIPT_PATH = _HARNESS_DIR / "arr_stub.py"
_FIXTURE_PATH = _HARNESS_DIR / "fixtures" / "triggarr-ci.toml"

_USERNAME = "ci-admin"
_FIRST_RUN_EXIT_TIMEOUT = 60.0
_FIRST_RUN_HEALTH_TIMEOUT = 60.0
_SEEDED_HEALTH_TIMEOUT = 90.0
_DOCKER_HEALTH_TIMEOUT = 120.0
_RESTART_HEALTH_TIMEOUT = 90.0
_LOG_TAIL_LINES = 200
_REDACTED = "***"

# Values that are valid JSON but not an object. Truncated JSON is deliberately absent.
_STATE_RECOVERY_CASES: tuple[tuple[str, bytes], ...] = (("list", b"[]"), ("number", b"42"), ("null", b"null"))
_RECOVERY_HEALTH_TIMEOUT = 90.0
# state.json is rewritten by the first search cycle's save. With the fixture's *arr unreachable,
# that cycle can spend two attempts of request_timeout (30 s) plus a 2 s retry delay on each
# wanted-queue fetch before it aborts and saves; slow DNS makes that the real wait (Greptile
# 4747168825). The loop returns as soon as the file is an object, so a passing run never waits this long.
_STATE_REWRITE_TIMEOUT = 150.0
_CRASH_CONFIRM_TIMEOUT = 15.0
_RECOVERY_WARNING = re.compile(r"State file \S+ held .+ where a JSON object was expected")
_CRASH_MARKERS: tuple[str, ...] = ("Traceback (most recent call last)", "AttributeError", "TypeError")

_STAGE_SCRIPT_PATH = _HARNESS_DIR / "fixtures" / "stage_v9_blocked_db.py"
_UPGRADE_ATTEMPTS = 6
_UPGRADE_EXIT_TIMEOUT = 60.0
_DB_FILE = "triggarr.db"
_ORIGINAL_BACKUP = "triggarr.v9-backup"
_BACKUP_NAME = re.compile(r"triggarr\.v9-backup(?:-[0-9]{8}T[0-9]{12}Z)?")
_MIGRATION_ROLLED_BACK = re.compile(r"Migration v10\b.*rolled back")
_BLOCKER_TABLE = "lifetime_stats_v10"
_RETAINED_RETRY_BACKUPS = 3


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="image_smoke", description="Shipped-image startup smoke driver.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Run every CISHIP-01 assertion against an image.")
    run_parser.add_argument("--image", required=True, help="Image reference to smoke-test.")
    run_parser.add_argument(
        "--expected-image-id-file",
        required=True,
        help="Path to a file containing the expected docker image ID (D-30).",
    )
    return parser


def _step_a_first_run(session: stack.HarnessSession, image: str) -> None:
    """Fresh volume, first boot: exits 1 after writing a default config, then serves setup."""
    logger.info("[smoke] step A: first-run default-config exit")
    volume = stack.create_volume(session, "firstrun-config")
    name, _port = stack.start_triggarr(session, role="firstrun", image=image, volume=volume, network=None)

    exit_code = stack.wait_for_exit(name, _FIRST_RUN_EXIT_TIMEOUT)
    boot_logs = stack.container_logs(name)
    if exit_code != 1 or "Default config written to" not in boot_logs:
        raise checks.SmokeCheckError(
            "first-run", f"expected exit 1 with a default-config log line, got exit={exit_code}"
        )

    stack.run_docker(["docker", "start", name])
    # Docker reassigns a fresh ephemeral host port on every "docker start" for a
    # dynamic (unspecified) host port -- the port captured at the initial "docker
    # run -d" no longer applies once the container has exited and restarted.
    restarted_port = stack.published_port(name, stack.APP_PORT)
    base = f"http://127.0.0.1:{restarted_port}"
    stack.wait_for_http_health(base, _FIRST_RUN_HEALTH_TIMEOUT)
    checks.check_setup_available(base)
    stack.exec_in(name, ["cat", "/config/triggarr.toml"])  # Must succeed: the app wrote a readable config.

    stack.stop_and_remove(name)
    stack.run_docker(["docker", "volume", "rm", volume])


def _step_b_seeded_run(
    session: stack.HarnessSession,
    image: str,
    username: str,
    disposable_password: str,
    disposable_wrong_password: str,
    known_names: dict[str, str],
) -> tuple[str, str, str, str]:
    """Seeded against the stub: setup, login, dashboard, and a writable, correctly-owned config."""
    logger.info("[smoke] step B: seeded run against the stub")
    network = stack.create_network(session, "net")

    stub_name, _stub_port = stack.start_stub(
        session,
        role="stub",
        image=image,
        network=network,
        api_key=stack.STUB_API_KEY,
        stub_script_path=str(_STUB_SCRIPT_PATH),
    )
    known_names["stub"] = stub_name

    config_volume = stack.create_volume(session, "config")
    stack.seed_volume(session, "config-seed", image=image, volume=config_volume, config_file=_FIXTURE_PATH)

    app_name, app_port = stack.start_triggarr(session, role="app", image=image, volume=config_volume, network=network)
    known_names["app"] = app_name
    base = f"http://127.0.0.1:{app_port}"

    stack.wait_for_http_health(base, _SEEDED_HEALTH_TIMEOUT)
    app_logs = stack.container_logs(app_name)
    if "Connection validated" not in app_logs:
        raise checks.SmokeCheckError("stub-connection", "app logs do not show a validated *arr connection")

    checks.check_static_assets(base)
    checks.check_setup_available(base)
    checks.complete_setup(base, username, disposable_password)
    checks.check_setup_closed(base)
    checks.check_protected_redirects_to_login(base)
    checks.check_login_rejected(base, username, disposable_wrong_password)
    cookie = checks.login(base, username, disposable_password)
    checks.check_dashboard(base, cookie)

    owner = stack.exec_in(app_name, ["stat", "-c", "%u:%g", "/config/triggarr.toml"]).stdout.strip()
    config_text = stack.exec_in(app_name, ["cat", "/config/triggarr.toml"]).stdout
    if owner != stack.RUN_UID_GID or f'username = "{username}"' not in config_text:
        raise checks.SmokeCheckError("config-write", f"unexpected config owner {owner!r} or missing admin username")

    stack.wait_for_docker_health(app_name, _DOCKER_HEALTH_TIMEOUT)
    return network, config_volume, app_name, base


def _step_c_restart(
    session: stack.HarnessSession,
    image: str,
    username: str,
    disposable_password: str,
    network: str,
    config_volume: str,
    app_name: str,
    known_names: dict[str, str],
    collected_logs: dict[str, str],
) -> tuple[str, str]:
    """Stop the first app container; a fresh one on the same volume still has the account."""
    logger.info("[smoke] step C: restart on the same volume")
    collected_logs["app"] = stack.container_logs(app_name)
    del known_names["app"]
    stack.stop_and_remove(app_name)

    app2_name, app2_port = stack.start_triggarr(
        session, role="app-2", image=image, volume=config_volume, network=network
    )
    known_names["app-2"] = app2_name
    base = f"http://127.0.0.1:{app2_port}"

    stack.wait_for_http_health(base, _RESTART_HEALTH_TIMEOUT)
    checks.check_setup_closed(base)
    cookie = checks.login(base, username, disposable_password)
    checks.check_dashboard(base, cookie)

    config_text = stack.exec_in(app2_name, ["cat", "/config/triggarr.toml"]).stdout
    if f'username = "{username}"' not in config_text:
        raise checks.SmokeCheckError("persistence", "config after restart no longer contains the admin username")

    return app2_name, base


def _step_d_missing_static_asset(app2_name: str, base: str) -> None:
    """Permanent negative (D-01/D-03): delete a packaged static asset, confirm the exact rejection."""
    logger.info("[smoke] step D: missing static asset negative")
    result = stack.exec_in(
        app2_name,
        ["python", "-c", "from triggarr.web.routes import STATIC_DIR; print(STATIC_DIR)"],
    )
    static_dir = result.stdout.strip()
    stack.exec_in(app2_name, ["rm", f"{static_dir}/css/output.css"], user="0")
    checks.expect_failure("static-asset-missing", checks.check_static_assets, base)
    logger.info("[smoke] negative static-asset-missing: rejected as expected")


def _count_recovery_warnings(logs: str) -> int:
    """Count log lines that report a non-object state file being set aside.

    Matched by meaning: the kind word and the rest of the sentence are not
    pinned, so rewording the message does not break the check (D-10).
    """
    return sum(1 for line in logs.splitlines() if _RECOVERY_WARNING.search(line))


def _has_crash_markers(logs: str) -> bool:
    """True when the logs show a Python crash (traceback or an attribute/type error)."""
    return any(marker in logs for marker in _CRASH_MARKERS)


def _start_recovered(
    session: stack.HarnessSession, image: str, role: str, volume: str, label: str, phase_word: str
) -> tuple[str, str]:
    """Start the app on the injected volume; report a crash as ``state-recovery-crash``, never as a timeout.

    A failed ``docker run`` (container never created, or created but never
    started) is a setup error, reported as ``state-recovery-start-failed``
    without Docker's output, so it is never mistaken for the recovery defect (D-02).
    """
    name = session.name(role)
    try:
        _name, port = stack.start_triggarr(session, role=role, image=image, volume=volume, network=None)
    except subprocess.CalledProcessError as exc:
        if list(exc.cmd[1:2]) == ["run"]:
            raise checks.SmokeCheckError(
                "state-recovery-start-failed",
                f"value {label}: docker run failed {phase_word} with exit code {exc.returncode}; "
                "setup error, not a recovery crash",
            ) from None
        # The container already exited, so Docker has no published port to read.
        _raise_recovery_crash(name, label, phase_word)
    except IndexError:
        # The container already exited, so Docker has no published port to read.
        _raise_recovery_crash(name, label, phase_word)
    base = f"http://127.0.0.1:{port}"
    try:
        stack.wait_for_health_or_exit(name, base, _RECOVERY_HEALTH_TIMEOUT)
    except checks.SmokeCheckError as exc:
        if exc.reason != "container-exited":
            raise
        _raise_recovery_crash(name, label, phase_word)
    return name, base


def _raise_recovery_crash(name: str, label: str, phase_word: str) -> NoReturn:
    exit_code = stack.wait_for_exit(name, _CRASH_CONFIRM_TIMEOUT)
    markers = _has_crash_markers(stack.container_logs(name))
    raise checks.SmokeCheckError(
        "state-recovery-crash",
        f"value {label}: container exited {phase_word} with exit code {exit_code}; crash markers in log: {markers}",
    )


def _check_set_aside(name: str, label: str, injected: bytes) -> None:
    result = stack.exec_in(name, ["sha256sum", "/config/state.json.corrupt"], user="0", check=False)
    if result.returncode != 0:
        raise checks.SmokeCheckError("state-recovery-setaside", f"value {label}: set-aside copy is missing")
    tokens = result.stdout.split()
    if not tokens or tokens[0] != hashlib.sha256(injected).hexdigest():
        raise checks.SmokeCheckError("state-recovery-setaside", f"value {label}: set-aside copy differs from injection")


def _wait_for_state_object(name: str, label: str) -> None:
    deadline = time.monotonic() + _STATE_REWRITE_TIMEOUT
    found = "unreadable"
    while True:
        result = stack.exec_in(name, ["cat", "/config/state.json"], check=False)
        if result.returncode == 0:
            try:
                value = json.loads(result.stdout)
            except ValueError:
                found = "unparseable"
            else:
                if isinstance(value, dict):
                    return
                found = type(value).__name__
        if time.monotonic() >= deadline:
            raise checks.SmokeCheckError("state-recovery-not-object", f"value {label}: state.json stayed {found}")
        time.sleep(1.0)


def _recover_one_state_value(
    session: stack.HarnessSession,
    image: str,
    username: str,
    disposable_password: str,
    collected_logs: dict[str, str],
    label: str,
    injected: bytes,
) -> None:
    """Run one injected value on its own volume and containers, then clean them up on every path."""
    live: dict[str, str] = {}
    volume = stack.create_volume(session, f"staterec-{label}-config")
    try:
        stack.seed_volume(session, f"staterec-{label}-seed", image=image, volume=volume, config_file=_FIXTURE_PATH)

        first_role = f"staterec-{label}-first"
        live[first_role] = session.name(first_role)
        name, port = stack.start_triggarr(session, role=first_role, image=image, volume=volume, network=None)
        stack.wait_for_http_health(f"http://127.0.0.1:{port}", _RECOVERY_HEALTH_TIMEOUT)
        checks.complete_setup(f"http://127.0.0.1:{port}", username, disposable_password)
        collected_logs[first_role] = stack.container_logs(name)
        stack.stop_and_remove(name)
        del live[first_role]

        with tempfile.TemporaryDirectory() as tmp:
            injected_file = Path(tmp) / "state.json"
            injected_file.write_bytes(injected)
            stack.seed_volume(
                session,
                f"staterec-{label}-inject",
                image=image,
                volume=volume,
                config_file=injected_file,
                dest_name="state.json",
            )

        recovered_role = f"staterec-{label}-recovered"
        live[recovered_role] = session.name(recovered_role)
        name, base = _start_recovered(session, image, recovered_role, volume, label, "after injection")
        checks.check_setup_closed(base)
        cookie = checks.login(base, username, disposable_password)
        checks.check_dashboard(base, cookie)

        _wait_for_state_object(name, label)
        _check_set_aside(name, label, injected)

        logs = stack.container_logs(name)
        collected_logs[recovered_role] = logs
        warnings = _count_recovery_warnings(logs)
        if warnings != 1:
            raise checks.SmokeCheckError("state-recovery-warning", f"value {label}: expected 1 warning, saw {warnings}")
        if _has_crash_markers(logs):
            raise checks.SmokeCheckError("state-recovery-traceback", f"value {label}: crash markers in recovered log")
        stack.stop_and_remove(name)
        del live[recovered_role]

        again_role = f"staterec-{label}-again"
        live[again_role] = session.name(again_role)
        name, _base = _start_recovered(session, image, again_role, volume, label, "on the next restart")
        logs = stack.container_logs(name)
        collected_logs[again_role] = logs
        if _count_recovery_warnings(logs) != 0:
            raise checks.SmokeCheckError("state-recovery-repeat", f"value {label}: warning repeated on next restart")
        if _has_crash_markers(logs):
            raise checks.SmokeCheckError("state-recovery-traceback", f"value {label}: crash markers on next restart")
        _check_set_aside(name, label, injected)
        stack.stop_and_remove(name)
        del live[again_role]
    finally:
        for role, live_name in live.items():
            collected_logs[role] = stack.container_logs(live_name)
            stack.run_docker(["docker", "rm", "-f", live_name], check=False)
        stack.run_docker(["docker", "volume", "rm", "-f", volume], check=False)


def _step_f_state_recovery(
    session: stack.HarnessSession,
    image: str,
    username: str,
    disposable_password: str,
    collected_logs: dict[str, str],
) -> None:
    """SMOKE-01: a state file holding ``[]``, ``42`` or ``null`` recovers on the shipped image.

    Each value gets its own volume and containers (D-07). When this check
    changes, re-demonstrate it per ``docs/ci-negative-demonstrations.md`` (D-03).
    """
    logger.info("[smoke] step F: non-object state file recovery")
    for label, injected in _STATE_RECOVERY_CASES:
        logger.info("[smoke] step F: value {label}", label=label)
        _recover_one_state_value(session, image, username, disposable_password, collected_logs, label, injected)
        logger.info("[smoke] step F: value {label} recovered", label=label)


def _backup_names(listing: list[str]) -> set[str]:
    """The file names in a volume listing that are v9 upgrade backups (original or timestamped retry)."""
    return {name for name in listing if _BACKUP_NAME.fullmatch(name)}


def _expected_final_backups(created_in_order: list[str]) -> set[str]:
    """The original backup plus the three most recently created retry backups.

    The expectation comes from the order in which the harness saw the names
    appear, independent of how the product sorts them (D-13).
    """
    retries = [name for name in created_in_order if name != _ORIGINAL_BACKUP]
    return {_ORIGINAL_BACKUP, *retries[-_RETAINED_RETRY_BACKUPS:]}


def _is_blocked_upgrade_failure(logs: str) -> bool:
    """True when one log line reports migration v10 rolled back and names the leftover table.

    Matched by meaning, so an unrelated startup failure cannot count as a
    failed upgrade (D-14). Both must be on the same line -- the product puts
    the blocker's error text on its rollback line -- so a rollback for some
    other reason does not pass just because another line names the table.
    """
    return any(_MIGRATION_ROLLED_BACK.search(line) and _BLOCKER_TABLE in line for line in logs.splitlines())


def _step_g_failed_upgrade_backups(
    session: stack.HarnessSession, image: str, collected_logs: dict[str, str]
) -> None:
    """SMOKE-02: six failed upgrades keep the original backup plus the three newest retries.

    Stages a genuine schema-v9 database with a leftover ``lifetime_stats_v10``
    table, which migration v10's own guard refuses, then starts the image six
    times on the same volume. Attempts publish no port and use a new container
    each, so every attempt's logs are separate. The step stops at the backup
    assertions and never removes the obstacle. When this check changes,
    re-demonstrate it per ``docs/ci-negative-demonstrations.md`` (D-03).
    """
    logger.info("[smoke] step G: bounded backups after repeated failed upgrades")
    live: dict[str, str] = {}
    volume = stack.create_volume(session, "upgrade-config")
    try:
        stack.seed_volume(session, "upgrade-seed", image=image, volume=volume, config_file=_FIXTURE_PATH)
        script_text = _STAGE_SCRIPT_PATH.read_text(encoding="utf-8")
        staged = stack.run_volume_helper(
            session,
            "upgrade-stage",
            image=image,
            volume=volume,
            entrypoint="python",
            command=["-c", script_text],
            read_only=False,
        )
        if staged.returncode != 0:
            raise checks.SmokeCheckError("upgrade-staging-failed", f"staging exited with code {staged.returncode}")

        listing = stack.list_volume_files(session, "upgrade-ls-0", image=image, volume=volume)
        if _DB_FILE not in listing or _backup_names(listing):
            raise checks.SmokeCheckError(
                "upgrade-staging-failed", "staged volume is missing the database or has backups"
            )
        source_sha = stack.sha256_volume_file(
            session, "upgrade-sha-source", image=image, volume=volume, file_name=_DB_FILE
        )

        created_in_order: list[str] = []
        original_sha = ""
        for attempt in range(1, _UPGRADE_ATTEMPTS + 1):
            before = _backup_names(listing)
            role = f"upgrade-attempt-{attempt}"
            # Registered before the start, as in step F, so a start that creates the container
            # but fails is still force-removed before the volume (Phase 92 Codex F001).
            live[role] = session.name(role)
            name = stack.start_triggarr_unpublished(session, role=role, image=image, volume=volume)
            exit_code = stack.wait_for_exit(name, _UPGRADE_EXIT_TIMEOUT)
            logs = stack.container_logs(name)
            collected_logs[role] = logs
            stack.run_docker(["docker", "rm", name])
            del live[role]
            listing = stack.list_volume_files(session, f"upgrade-ls-{attempt}", image=image, volume=volume)
            after = _backup_names(listing)

            if exit_code == 0:
                raise checks.SmokeCheckError("upgrade-exit-zero", f"attempt {attempt} exited with code 0")
            if not _is_blocked_upgrade_failure(logs):
                raise checks.SmokeCheckError(
                    "upgrade-wrong-failure", f"attempt {attempt} (exit {exit_code}) did not show the migration rollback"
                )
            new_names = after - before
            if len(new_names) != 1:
                raise checks.SmokeCheckError(
                    "upgrade-backup-missing", f"attempt {attempt}: {len(new_names)} new backup names, expected 1"
                )
            (new_name,) = new_names
            if attempt == 1:
                if new_name != _ORIGINAL_BACKUP:
                    raise checks.SmokeCheckError(
                        "upgrade-original-missing", "attempt 1 did not create the original backup"
                    )
                original_sha = stack.sha256_volume_file(
                    session, "upgrade-sha-original-1", image=image, volume=volume, file_name=_ORIGINAL_BACKUP
                )
                if original_sha != source_sha:
                    raise checks.SmokeCheckError(
                        "upgrade-original-mismatch", "original backup differs from the database"
                    )
            elif new_name == _ORIGINAL_BACKUP or _ORIGINAL_BACKUP not in after:
                raise checks.SmokeCheckError(
                    "upgrade-original-changed", f"attempt {attempt} touched the original backup"
                )
            created_in_order.append(new_name)
            logger.info(
                "[smoke] step G: attempt {attempt} exit {code} new backup {backup}",
                attempt=attempt,
                code=exit_code,
                backup=new_name,
            )

        final = _backup_names(listing)
        if _ORIGINAL_BACKUP not in final:
            raise checks.SmokeCheckError("upgrade-original-changed", "original backup is gone after the last attempt")
        if final != _expected_final_backups(created_in_order):
            raise checks.SmokeCheckError(
                "upgrade-backup-cap", f"expected 4 backups, found {len(final)}: {sorted(final)}"
            )
        original_last = stack.sha256_volume_file(
            session, "upgrade-sha-original-6", image=image, volume=volume, file_name=_ORIGINAL_BACKUP
        )
        if original_last != original_sha:
            raise checks.SmokeCheckError(
                "upgrade-original-changed",
                "original backup content changed during the attempts (a byte-identical rewrite is not detected)",
            )
        source_last = stack.sha256_volume_file(
            session, "upgrade-sha-source-6", image=image, volume=volume, file_name=_DB_FILE
        )
        if source_last != source_sha:
            raise checks.SmokeCheckError("upgrade-source-changed", "database changed during the failed upgrades")
    finally:
        for role, live_name in live.items():
            collected_logs[role] = stack.container_logs(live_name)
            stack.run_docker(["docker", "rm", "-f", live_name], check=False)
        stack.run_docker(["docker", "volume", "rm", "-f", volume], check=False)


def _step_e_log_hygiene(
    known_names: dict[str, str], collected_logs: dict[str, str], secret_values: list[str]
) -> None:
    """Every container's logs must be free of every disposable credential this run minted."""
    logger.info("[smoke] step E: log hygiene across containers")
    for role, name in known_names.items():
        collected_logs[role] = stack.container_logs(name)
    for role, logs in collected_logs.items():
        for value in secret_values:
            if value and value in logs:
                raise checks.SmokeCheckError("secret-in-logs", f"container role {role!r} shows a disposable secret")


def _dump_logs(known_names: dict[str, str], collected_logs: dict[str, str], secret_values: list[str]) -> None:
    """On failure, log the last lines of every known container's logs with every secret value blanked out."""
    for role, name in known_names.items():
        collected_logs[role] = stack.container_logs(name)
    for role, logs in collected_logs.items():
        redacted = logs
        for value in secret_values:
            if value:
                redacted = redacted.replace(value, _REDACTED)
        tail = "\n".join(redacted.splitlines()[-_LOG_TAIL_LINES:])
        logger.error("[smoke] {role} container logs (tail, redacted):\n{tail}", role=role, tail=tail)


def _run(image: str, expected_image_id_file: Path) -> int:
    expected_id = expected_image_id_file.read_text(encoding="utf-8").strip()
    session = stack.new_session("smoke")
    logger.info("[smoke] session {sid}", sid=session.session_id)

    username = _USERNAME
    # Disposable per run; never written anywhere other than this process's own memory
    # and the two form-submissions below.
    disposable_password = secrets.token_urlsafe(18)
    disposable_wrong_password = secrets.token_urlsafe(18)
    secret_values = [disposable_password, disposable_wrong_password, stack.STUB_API_KEY]

    known_names: dict[str, str] = {}
    collected_logs: dict[str, str] = {}

    try:
        logger.info("[smoke] step 0: verify image identity")
        stack.assert_image_identity(image, expected_id)

        _step_a_first_run(session, image)

        network, config_volume, app_name, _app_base = _step_b_seeded_run(
            session, image, username, disposable_password, disposable_wrong_password, known_names
        )

        app2_name, app2_base = _step_c_restart(
            session,
            image,
            username,
            disposable_password,
            network,
            config_volume,
            app_name,
            known_names,
            collected_logs,
        )

        _step_d_missing_static_asset(app2_name, app2_base)

        _step_f_state_recovery(session, image, username, disposable_password, collected_logs)

        _step_g_failed_upgrade_backups(session, image, collected_logs)

        _step_e_log_hygiene(known_names, collected_logs, secret_values)

        logger.info("SMOKE PASSED")
        return 0
    except checks.SmokeCheckError as exc:
        logger.error("SMOKE FAILED [{}] {}", exc.reason, exc.detail)
        _dump_logs(known_names, collected_logs, secret_values)
        return 1
    except Exception as exc:  # Top-level driver boundary: never exit without tearing down.
        logger.error("SMOKE FAILED [{}] {}", "unexpected-error", type(exc).__name__)
        _dump_logs(known_names, collected_logs, secret_values)
        return 1
    finally:
        session.teardown()


def main(argv: list[str]) -> int:
    """Parse CLI args and run the smoke sequence; always returns 0 (pass) or 1 (fail)."""
    logger.remove()
    logger.add(sys.stderr, format="{message}", level="INFO")

    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return _run(image=args.image, expected_image_id_file=Path(args.expected_image_id_file))
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
