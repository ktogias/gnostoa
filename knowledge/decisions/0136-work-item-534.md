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
    title: "GHSA-q5j8-xrw5-8mhf / CVE-2026-144391 (filelock < 4.3.0, fixed 4.3.0, low severity)"
  - id: evidence-f1c34ef0a4fd38a509a482cbaa8088f5b6ce213a78c5acdd8c1fbccb18f5d485
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0062-require-proportionate-prior-art-and-reuse-review.md"
    title: "Proportionate prior-art and reuse review"
  - id: evidence-b4cec1da5facab04dd1eb3eab47f9dc08770560f24065b990e62f49fdb934c51
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0095-refresh-vulnerable-development-dependency-pins.md"
    title: "Refresh vulnerable development dependency pins"
  - id: evidence-df4b2a1cf68b2cf937ef6369f26889e5b05cb88b8d83693fbf91cbc9baaa30ac
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0099-route-the-architecture-inheritance-gate-from-source.md"
    title: "Route the architecture-inheritance gate from source"
  - id: evidence-af0eb8e0e201078ce4bf24b34b5f60f73fa3ed92e5f552f29992b212beecbd38
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0115-refresh-the-development-lock-certifi-for-a-compromised-root.md"
    title: "Refresh the development lock certifi pin (evidence pattern)"
  - id: evidence-46b7e59e4d4032eb8e42164e1cecdad0d3e85cc6668337424217c47debc7b257
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0116-refresh-the-development-lock-filelock-and-setuptools-pins.md"
    title: "Refresh the development lock filelock and setuptools pins (evidence pattern)"
  - id: evidence-dd661ca7537935eede8f4affea78eb07900e9c7f7dd3a23646b8b7e54916b3bf
    resource: "https://github.com/ktogias/gnostoa/blob/a94b8346499691b82993eeb3fe3e8f82ace7a2bb/knowledge/decisions/0121-refresh-the-development-lock-msgpack-pin.md"
    title: "Refresh the development lock msgpack pin (evidence pattern)"
x-project-knowledge:
  id: kit.decision.0136.work-item-534
  owners:
    - team:gnostoa-maintainers
  scope:
    - gnostoa
  relations:
    - kind: references
      target: /decisions/0112-admit-merges-through-a-required-provider-neutral-merge-admission-verdict.md
    - kind: references
      target: /decisions/0062-require-proportionate-prior-art-and-reuse-review.md
    - kind: references
      target: /decisions/0095-refresh-vulnerable-development-dependency-pins.md
    - kind: references
      target: /decisions/0099-route-the-architecture-inheritance-gate-from-source.md
    - kind: references
      target: /decisions/0115-refresh-the-development-lock-certifi-for-a-compromised-root.md
    - kind: references
      target: /decisions/0116-refresh-the-development-lock-filelock-and-setuptools-pins.md
    - kind: references
      target: /decisions/0121-refresh-the-development-lock-msgpack-pin.md
---

# Restore required verification for development.lock

## Context

Required verification (`development_audit` in `ci/verify extended`, run `47702283677`) fails on the protected input `requirements/development.lock` with `filelock==4.2.1` due to published vulnerability advisories (including `GHSA-q5j8-xrw5-8mhf` / `CVE-2026-144391`, low severity) resolved in `filelock==4.3.0`. The tracked repair already has a candidate (`8611f88d139e261967052062f7dfe429bcb8547e`) with a passing required check (`146130712416`) for the replacement. A standalone proposal on the unchanged input would inherit the failure.

This changes the development and CI dependency lock, so it is a `critical` change under `policy/change-control.yaml` (`failing_evidence: required`), requiring Owner approval.

## Prior-art and reuse disposition

No custom work was written. The repository already owns the mechanism that found this (`pip_audit` behind `development_audit`) and the wheel-only, hash-required lock in `requirements/development.lock`. Decisions `0115`, `0116`, and `0121` are reused as the **evidence pattern**, and Decision `0095` for its rules that the fix version is pinned and nothing else moves. None is reused as standing authority. The review is the proportionate one of Decision `0062`, with inheritance routed as Decision `0099` requires.

## Decision

1. **Pin `filelock==4.3.0` and keep the verified replacement byte for byte.** Review the pinned `requirements/development.lock` replacement updating `filelock` from `4.2.1` to `4.3.0` (lines 277–278, `sha256:f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`, resolving the required verification failure in run `47702283677`) together with this Decision in the same Change Request. Decision 0112 governs merge admission; this Decision requests Owner approval for the `filelock` `4.2.1` to `4.3.0` replacement itself.

2. **Wheel-hash verification.** `filelock-4.3.0-py3-none-any.whl` was downloaded from PyPI into a separate temporary directory (`python3 -m pip download --no-deps --only-binary :all: --dest <tmpdir> filelock==4.3.0`) and read as a zip without executing it:
   - Exact size: `244,553` bytes, matching the index.
   - SHA-256, computed locally from the downloaded wheel bytes: `f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`, matching `requirements/development.lock:277-278` and the PyPI index `archive_info.hashes.sha256`.
   - Zip metadata (`filelock-4.3.0.dist-info/METADATA`): `Name: filelock`, `Version: 4.3.0`, `Requires-Python: >=3.11` (covering supported Python 3.11 and 3.12).
   - Required dependencies: none.
   - Index status: `is_yanked: false` (not yanked).

3. **Consumer compatibility.** In the development image, `filelock` is required only by `CacheControl`'s `filecache` extra (`BaseFileLock`, `FileLock`, `UnixFileLock`), which `pip-audit`'s cache uses. `filelock` 4.0.0's breaking changes were confined to `SoftReadWriteLock`. `CacheControl`'s `FileCache` imports `BaseFileLock` and uses `FileLock(path + ".lock")`; exercising `FileCache.set`, `FileCache.get`, and `FileCache.delete` under `UnixFileLock` in the development container succeeded (`get` returned the stored bytes and `delete` removed the entry).

4. **`pip_audit` before and after, bound to the exact lock SHA-256.** Run in the repository's `development` container image (`Python 3.12.14`, `pip-audit 2.10.1`) with:
   ```
   python3 -m pip_audit --no-deps --strict --progress-spinner off --requirement requirements/development.lock
   python3 -m pip_audit --no-deps --strict --progress-spinner off --requirement requirements/runtime.lock
   ```
   - Before (`gnostoa-main`, `requirements/development.lock`, SHA-256 `bb6565714c919f95a115e92e23c5c78786f4c571eae61d62ffcb645e88f400e1`, `filelock==4.2.1`): `development_audit` failed in run `47702283677` (`GHSA-q5j8-xrw5-8mhf` / `CVE-2026-144391`).
   - After (`requirements/development.lock`, SHA-256 `61d1533237e32f86e0a91c845566761e1219a99c4668eb4396ca383c0311d509`, `filelock==4.3.0`): exited `0` with `No known vulnerabilities found`.
   - `requirements/runtime.lock` (SHA-256 `13bb49973242a35c068e0410694f666e58e4f7e8508866e7e42f2289c9f44d76`, unchanged): exited `0` with `No known vulnerabilities found`.

5. **Dry-run resolution proof.** In the `development` container image built from the previous lock (`filelock==4.2.1`), `python3 -m pip install --dry-run --quiet --report - --requirement requirements/development.lock` (with `--require-hashes` and `--only-binary :all:` enforced by the lock's own option lines) exited `0`. Its `--report` JSON `install` list contains **exactly one entry** (`filelock` `4.3.0`, `is_yanked: false`, `sha256:f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`), proving only `filelock 4.3.0` moves and no transitive distribution changes.

6. **No standing update authority.** A later advisory is a later change, with its own class, evidence, and Owner approval.

## Consequences

- If adopted, `requirements/development.lock` is updated to `filelock==4.3.0` and required verification is restored on the combined revision. If declined, the current input remains in place and required verification remains blocked until another admitted change repairs it.
- Review this draft together with the retained repair. Verification and Owner approval cover the same revision. The proposal grants no scope for other changes.
