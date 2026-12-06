---
phase: quick 261206-ssl
reviewed: 2026-12-06
iteration: 1
reviewed_head: 0f729f7eb27ae964e6b6eb01d9f5a5acaea93812
diff_base: f94a3aa8
depth: standard
files_reviewed: 1
files_reviewed_list:
  - Dockerfile
findings:
  critical: 0
  warning: 0
  info: 1
  total: 1
status: issues_found
---

# Quick 261206-ssl: Code Review Report

**Reviewed:** 2026-12-06
**Depth:** standard
**Files Reviewed:** 1
**Status:** issues_found (Info only, nothing blocking)

## Summary

Reviewed `git diff f94a3aa8..0f729f7e -- Dockerfile`. The existing targeted security-upgrade RUN step in the production stage now also upgrades `libssl3t64`, `openssl` and `openssl-provider-legacy`. It checks that each one's installed version is at least `3.5.10-1~deb13u1`. The diff touches only the Dockerfile: this RUN step and its comment. There are no BLOCKER or WARNING findings. One Info item notes that the local evidence image was built on an outdated base image, so it does not represent the image CI builds.

What I checked and the result:

- **Shell/apt correctness.** All links in the chain are joined with `&&`, and the new package names continue the `apt-get install` line with a trailing `\`, so they are arguments to the same `--only-upgrade` call. `${Version}` sits inside single quotes, so neither Docker nor the shell expands it. This is the same construct the zlib1g and libzstd1 lines already use.
- **Version-comparison semantics (`~`).** I ran `dpkg --compare-versions X ge 3.5.10-1~deb13u1` inside `triggarr:osfix`. These versions pass: `3.5.10-1~deb13u1`, `3.5.10-1~deb13u2`, `3.5.10-1`, `3.5.10-1+deb13u1` and `3.5.11-1~deb13u1`. These versions fail: `3.5.9-1~deb13u1` (the version in the released v2.14.0 image), `3.5.9-1+deb13u1`, `3.5.10-0`, `3.5.4-1~deb13u2` and the empty string. So the tilde sorts as intended: it accepts later security and point releases and rejects the vulnerable builds. The threshold is the exact security-release version, not a looser `3.5.10` that a `~` pre-release could slip past. OpenSSL has no epoch, so a threshold without an epoch is correct.
- **Missing-package fail-closed.** All three packages are present in the base image. Local `python:3.13-slim` has 3.5.7-1~deb13u3, and the released v2.14.0 image (amd64) has 3.5.9-1~deb13u1. So `--only-upgrade` has something to upgrade. If a package ever disappeared, `dpkg-query` would print nothing and `"" ge 3.5.10-1~deb13u1` exits 1, as confirmed above, so the build would fail rather than pass silently.
- **Installed versions.** `triggarr:osfix` (arm64) reports `3.5.10-1~deb13u1` for all three packages. `openssl version` and Python's `ssl.OPENSSL_VERSION` both report `OpenSSL 3.5.10 1 Dec 2026`, so the Python runtime loads the upgraded library.
- **Nothing else changes (on the local base).** I diffed the full `dpkg-query -W` package list of local `python:3.13-slim` against `triggarr:osfix`. Only the five targeted packages differ: the three OpenSSL packages, plus zlib1g and libzstd1 from the earlier fixes. libc6 stays at 2.41-12+deb13u4 and no new packages are added. See IN-01 for what this does and does not show about the CI image.
- **Stage placement.** The step is in Stage 3, the unnamed final `FROM python:3.13-slim` at line 38. It is not in `builder` or `deps`, so the upgraded libraries ship in the runtime image. It runs before the pip installs, so the `ssl` module picks up the new library.
- **Layer, cache and apt lists.** The RUN text changed, so the cached layer is invalidated. `rm -rf /var/lib/apt/lists/*` runs in the same layer as `apt-get update`. `/var/lib/apt/lists/` is empty in `triggarr:osfix` (0 entries).
- **Comment and removal guidance.** The new comment lines list the packages, CVEs and threshold, in a layout consistent with the existing entries. The removal guidance (fixed in 261129-zst IN-01) is phrased per package: "remove that package from the install list AND its dpkg --compare-versions line; when no package is left, remove the whole step". It still reads correctly with three more packages. The three OpenSSL packages come from one source package and will reach the base image together, so in practice they will be removed together.
- **Policy consistency.** The os-scan policy wording about targeted in-image upgrades is already backlogged (261129-zst IN-02), so I have not raised it again here.

## Info

### IN-01: The local evidence image was built on an outdated base image, not the base CI builds on

**File:** `Dockerfile:38,56-64` (evidence, not code)
**Issue:** The local `python:3.13-slim` that `triggarr:osfix` was built from is dated 2026-11-05 (`/etc/debian_version` 13.7, libc6 2.41-12+deb13u4). The released `ghcr.io/thejuran/triggarr:v2.14.0` image already has a newer base: base-files 13.8+deb13u8, libc6/libc-bin 2.41-12+deb13u5, OpenSSL 3.5.9-1~deb13u1. So `triggarr:osfix` has an *older* libc6 than the image already in production. CI builds amd64 on a fresh runner with a freshly pulled base. That means the two pieces of local evidence apply to a different starting point than the image CI will scan and publish:
- "0 blocking findings" from the local Trivy run;
- "the upgrade pulled in no other packages".

The Dockerfile change itself is still correct for either base. On the fresh base the step upgrades 3.5.9 to 3.5.10, and the version checks fail the build if that does not happen. The authoritative evidence is the CI `os-scan` job on the PR head.
**Fix:** No code change. Either rebuild locally with `docker build --pull` (and `--platform linux/amd64` to match CI) before citing the local Trivy result, or cite the CI `os-scan` job on 0f729f7e as the evidence instead of the local run. In the checkpoint record, do not describe the local `triggarr:osfix` result as matching the published image.

## Set aside (needs ruling)

None.

---

_Reviewed: 2026-12-06_
_Reviewer: Claude (bm-code-reviewer)_
_Depth: standard_

## Dispositions (2026-12-06)

- **IN-01:** accepted. The local arm64 build is supporting evidence only. The authoritative evidence is CI's `os-scan` job (fresh amd64 base, pinned Trivy 0.76.1, `os-scan-gate.cjs`) on the PR head, which is recorded in the PR's checkpoint record. No code change.
