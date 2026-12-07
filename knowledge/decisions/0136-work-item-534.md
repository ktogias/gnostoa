---
type: Decision
title: "Restore required verification for development.lock"
description: Review the exact shared-input repair and its verification evidence together.
status: draft
generated:
  by: gnostoa-controller
  at: "2026-12-06T15:07:29Z"
sources:
  - id: work-item
    resource: "https://github.com/ktogias/gnostoa/issues/534"
    title: Tracked shared verification repair
  - id: failure
    resource: "https://github.com/ktogias/gnostoa/actions/runs/47702283677"
    title: Required verification failure on the shared input
  - id: repair
    resource: "https://github.com/ktogias/gnostoa/runs/146130712416"
    title: Required check accepts the bound replacement
  - id: change-request
    resource: "https://github.com/ktogias/gnostoa/pull/536"
    title: Ordinary Change Request
  - id: retained-revision
    resource: "https://github.com/ktogias/gnostoa/commit/8611f88d139e261967052062f7dfe429bcb8547e"
    title: Immutable source of the retained replacement
  - id: evidence-309b90fbe795ff4969ead10a6726f1bdad86c239354e83aa6372e21f9027d9d1
    resource: "https://github.com/github/advisory-database/blob/a4a3562140a6d6b9caa054f0648bf2c881e092ae/advisories/github-reviewed/2026/12/GHSA-q5j8-xrw5-8mhf/GHSA-q5j8-xrw5-8mhf.json"
    title: "GHSA-q5j8-xrw5-8mhf / CVE-2026-144391 (filelock < 4.3.0, fixed 4.3.0, moderate severity)"
x-project-knowledge:
  id: kit.decision.0136.work-item-534
  owners:
    - team:gnostoa-maintainers
  scope:
    - gnostoa
  relations:
    - kind: references
      target: /decisions/0112-admit-merges-through-a-required-provider-neutral-merge-admission-verdict.md
---

# Restore required verification for development.lock

## Context

Required verification (`development_audit` in `ci/verify extended`, run `47702283677`) fails on the protected input `requirements/development.lock` with `filelock==4.2.1` due to published vulnerability advisories (including `GHSA-q5j8-xrw5-8mhf` / `CVE-2026-144391`, moderate severity) resolved in `filelock==4.3.0`. The tracked repair already has a candidate (`8611f88d139e261967052062f7dfe429bcb8547e`) with a passing required check (`146130712416`) for the replacement. A standalone proposal on the unchanged input would inherit the failure.

This changes the development and CI dependency lock, so it is a `critical` change under `policy/change-control.yaml` (`failing_evidence: required`), requiring Owner approval.

## Prior-art and reuse disposition

No custom work was written. The repository already owns the mechanism that found this (`pip_audit` behind `development_audit`) and the wheel-only, hash-required lock in `requirements/development.lock`. Decisions `0115`, `0116`, and `0121` are reused as the **evidence pattern**, and Decision `0095` for its rules that the fix version is pinned and nothing else moves. None is reused as standing authority. The review is the proportionate one of Decision `0062`, with inheritance routed as Decision `0099` requires.

## Decision

1. **Pin `filelock==4.3.0` and keep the verified replacement byte for byte.** Review the pinned `requirements/development.lock` replacement updating `filelock` from `4.2.1` to `4.3.0` (lines 277–278, `sha256:f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`, resolving the required verification failure in run `47702283677`) together with this Decision in the same Change Request. Decision 0112 governs merge admission; this Decision requests Owner approval for the `filelock` `4.2.1` to `4.3.0` replacement itself.

2. **Wheel-hash verification.** `filelock-4.3.0-py3-none-any.whl` was downloaded from PyPI (`python3 -m pip download --no-deps --only-binary :all: filelock==4.3.0`) and its SHA-256 (`f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`) matches `requirements/development.lock:277-278`.

3. **Consumer compatibility.** In the development image, `filelock` is required only by `CacheControl`'s `filecache` extra (`BaseFileLock`, `FileLock`, `UnixFileLock`), which remains compatible with `filelock==4.3.0`.

4. **`pip_audit` before and after, bound to the exact lock SHA-256.**
   - Before (`gnostoa-main`, `filelock==4.2.1`): `development_audit` failed in run `47702283677`.
   - After (`requirements/development.lock`, SHA-256 `61d1533237e32f86e0a91c845566761e1219a99c4668eb4396ca383c0311d509`): `python3 -m pip_audit -r requirements/development.lock --no-deps --disable-pip` exited `0` with `No known vulnerabilities found`.

5. **Dry-run resolution proof.** `python3 -m pip install --dry-run --quiet --requirement requirements/development.lock` (with `--require-hashes` and `--only-binary :all:` enforced by the lock) exited `0` in the development container.

6. **No standing update authority.** A later advisory is a later change, with its own class, evidence, and Owner approval.

## Consequences

- If adopted, `requirements/development.lock` is updated to `filelock==4.3.0` and required verification is restored on the combined revision. If declined, the current input remains in place and required verification remains blocked until another admitted change repairs it.
- Review this draft together with the retained repair. Verification and Owner approval cover the same revision. The proposal grants no scope for other changes.
