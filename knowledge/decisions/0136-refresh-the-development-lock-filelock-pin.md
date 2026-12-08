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
  - id: evidence-b66190125f9f2a21c5a8d59362d24f1dd838a50b763160a4ef5a357f01222696
    resource: "https://github.com/ktogias/gnostoa/actions/runs/47702283677/artifacts/16010650225"
    title: "Original machine-readable CI audit"
x-project-knowledge:
  id: kit.decision.0136.refresh-the-development-lock-filelock-pin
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

Required verification (`development_audit` in `ci/verify extended`, Issue #534's earlier failing run `47574028607` and archived audit run `47702283677`) fails on the protected input `requirements/development.lock` with `filelock==4.2.1` due to published vulnerability advisories (including `GHSA-q5j8-xrw5-8mhf` / `CVE-2026-144391`, low severity) resolved in `filelock==4.3.0`. The tracked repair already has a candidate (`8611f88d139e261967052062f7dfe429bcb8547e`) with a passing required check (`146130712416`) for the replacement. A standalone proposal on the unchanged input would inherit the failure.

**Chronology violation (`AGENTS.md` verification-first).** Commit `8611f88d139e261967052062f7dfe429bcb8547e` (`2026-12-06T14:46:41Z`) modified `requirements/development.lock` before Decision 0136 was generated (`2026-12-06T15:07:29Z`) and before run `47702283677` (`2026-12-06T21:11:08Z`); Issue #534's earlier failing run `47574028607` is the pre-existing failing evidence on `requirements/development.lock` before `8611f88d1`, whereas `47702283677` is a later run on `d3d461a9687daf91fb92fa599f210e8de7a21a53` and the `2026-12-08` `pip_audit` run is reconstructed post-hoc evidence rather than test-first chronology.

This changes the development and CI dependency lock, so it is a `critical` change under `policy/change-control.yaml` (`failing_evidence: required`), requiring Owner approval.

**Provenance.** The initial draft of this Decision was generated by `gnostoa-controller` at `2026-12-06T15:07:29Z`, and `generated.by: gnostoa-controller` is preserved as the truthful generating actor rather than inventing a model identity. Subsequent review-remediation edits were authored by `gnostoa-agent[bot]` and are recorded in the commit history.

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
   - Renderer provenance: commit `8611f88d139e261967052062f7dfe429bcb8547e` updated `requirements/development.lock` directly without documenting a `python -m tools.requirements_lock --lock requirements/development.lock --write` run; the wheel hash, metadata, and `is_yanked: false` status were verified directly against PyPI and `requirements/development.lock:277-278`.

3. **Consumer compatibility.** In the development image, `filelock` is required only by `CacheControl`'s `filecache` extra (`BaseFileLock`, `FileLock`, `UnixFileLock`), which `pip-audit`'s cache uses. `filelock` 4.0.0's breaking changes were confined to `SoftReadWriteLock`. `CacheControl`'s `FileCache` imports `BaseFileLock` and uses `FileLock(path + ".lock")`; exercising `FileCache.set`, `FileCache.get`, and `FileCache.delete` under `UnixFileLock` in the development container succeeded (`get` returned the stored bytes and `delete` removed the entry).

4. **`pip_audit` before and after, bound to the exact lock SHA-256.** Run in the repository's `development` container image (`Python 3.12.14`, `pip-audit 2.10.1`) with:
   ```
   python3 -m pip_audit --no-deps --strict --progress-spinner off --requirement requirements/development.lock
   python3 -m pip_audit --no-deps --strict --progress-spinner off --requirement requirements/runtime.lock
   ```
   - Before (`gnostoa-main`, `requirements/development.lock`, SHA-256 `bb6565714c919f95a115e92e23c5c78786f4c571eae61d62ffcb645e88f400e1`, `filelock==4.2.1`): `development_audit` failed in run `47702283677` (`extended` job `146249077082`), and its archived [Original CI audit artifact](https://github.com/ktogias/gnostoa/actions/runs/47702283677/artifacts/16010650225) (audit JSON SHA-256 `b66190125f9f2a21c5a8d59362d24f1dd838a50b763160a4ef5a357f01222696`) records 30 raw observations in 30 distinct alias groups against `filelock==4.2.1` (all fixed in `filelock==4.3.0`, enumerated in the [Archived dependency audit evidence](#archived-dependency-audit-evidence) table below). Because `git diff gnostoa-main -- requirements/development.lock` changes only `filelock` from `4.2.1` to `4.3.0`, all vulnerabilities resolved by this change are those affecting `filelock==4.2.1` and fixed in `filelock==4.3.0`.
   - After (`requirements/development.lock`, SHA-256 `61d1533237e32f86e0a91c845566761e1219a99c4668eb4396ca383c0311d509`, `filelock==4.3.0`): reconstructed `pip_audit --format json` run on `2026-12-08` in the development container exited `0` with `No known vulnerabilities found` (0 vulnerabilities across all 70 pinned dependencies).
   - `requirements/runtime.lock` (SHA-256 `13bb49973242a35c068e0410694f666e58e4f7e8508866e7e42f2289c9f44d76`, unchanged): exited `0` with `No known vulnerabilities found`.

5. **Dry-run resolution proof.** In the `development` container image built from the previous lock (`filelock==4.2.1`), `python3 -m pip install --dry-run --quiet --report - --requirement requirements/development.lock` (with `--require-hashes` and `--only-binary :all:` enforced by the lock's own option lines) exited `0`. Its `--report` JSON `install` list contains **exactly one entry** (`filelock` `4.3.0`, `is_yanked: false`, `sha256:f933f39f7e01249a4a49b9abab30edc6d4b874624c3de5dd0b0d137aa8adb979`), proving only `filelock 4.3.0` moves and no transitive distribution changes.

6. **No standing update authority.** A later advisory is a later change, with its own class, evidence, and Owner approval.

## Consequences

- If adopted, `requirements/development.lock` is updated to `filelock==4.3.0` and required verification is restored on the combined revision. If declined, the current input remains in place and required verification remains blocked until another admitted change repairs it.
- Review this draft together with the retained repair. Verification and Owner approval cover the same revision. The proposal grants no scope for other changes.

## Archived dependency audit evidence

[Original CI audit artifact](https://github.com/ktogias/gnostoa/actions/runs/47702283677/artifacts/16010650225) from the run started at 2026-12-06T21:11:08Z on evaluated revision `d3d461a9687daf91fb92fa599f210e8de7a21a53`. Audit JSON SHA-256 `b66190125f9f2a21c5a8d59362d24f1dd838a50b763160a4ef5a357f01222696`.

The audited `requirements/development.lock` has SHA-256 `bb6565714c919f95a115e92e23c5c78786f4c571eae61d62ffcb645e88f400e1`. The unchanged replacement has SHA-256 `61d1533237e32f86e0a91c845566761e1219a99c4668eb4396ca383c0311d509`. The original audit reported 30 raw observations in 30 distinct alias groups. Affected range and severity are current advisory metadata, read separately from the historical artifact.

| Package | Audited version | ID | Aliases | Affected range | Severity | Fixed versions | Reference |
| --- | --- | --- | --- | --- | --- | --- | --- |
| filelock | 4.2.1 | CVE-2026-144333 | GHSA-f65c-c2qh-wf3m | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-f65c-c2qh-wf3m) |
| filelock | 4.2.1 | CVE-2026-144334 | GHSA-fmp2-7mgr-gp5h | < 4.3.0 | medium | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-fmp2-7mgr-gp5h) |
| filelock | 4.2.1 | CVE-2026-144335 | GHSA-cx2x-xp53-fq3w | < 4.3.0 | medium | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-cx2x-xp53-fq3w) |
| filelock | 4.2.1 | CVE-2026-144336 | GHSA-qg3h-xpfc-449f | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-qg3h-xpfc-449f) |
| filelock | 4.2.1 | CVE-2026-144338 | GHSA-5qxg-3g64-7g62 | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-5qxg-3g64-7g62) |
| filelock | 4.2.1 | CVE-2026-144339 | GHSA-57mc-wxv7-332q | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-57mc-wxv7-332q) |
| filelock | 4.2.1 | CVE-2026-144340 | GHSA-c7vg-7rqj-fjhq | < 4.3.0 | medium | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-c7vg-7rqj-fjhq) |
| filelock | 4.2.1 | CVE-2026-144342 | GHSA-jcqr-c9r9-vgjh | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-jcqr-c9r9-vgjh) |
| filelock | 4.2.1 | CVE-2026-144349 | GHSA-jcf5-mpj4-xfg8 | >= 4.2.1, <= 4.2.12 | medium | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-jcf5-mpj4-xfg8) |
| filelock | 4.2.1 | CVE-2026-144350 | GHSA-gvhc-qmqx-22pq | >= 4.2.1, <= 4.2.12 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-gvhc-qmqx-22pq) |
| filelock | 4.2.1 | CVE-2026-144351 | GHSA-69rv-9gxw-r2jh | >= 4.2.1, <= 4.2.12 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-69rv-9gxw-r2jh) |
| filelock | 4.2.1 | CVE-2026-144352 | GHSA-v72p-9mx4-gh3c | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-v72p-9mx4-gh3c) |
| filelock | 4.2.1 | CVE-2026-144353 | GHSA-hjx8-83j4-9x3q | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-hjx8-83j4-9x3q) |
| filelock | 4.2.1 | CVE-2026-144381 | GHSA-gqj6-5294-r46r | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-gqj6-5294-r46r) |
| filelock | 4.2.1 | CVE-2026-144382 | GHSA-7mx6-8qvh-pvc4 | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-7mx6-8qvh-pvc4) |
| filelock | 4.2.1 | CVE-2026-144383 | GHSA-8gxc-gmm5-cjc4 | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-8gxc-gmm5-cjc4) |
| filelock | 4.2.1 | CVE-2026-144384 | GHSA-h4mc-mqxc-5vrm | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-h4mc-mqxc-5vrm) |
| filelock | 4.2.1 | CVE-2026-144385 | GHSA-vggp-mrgc-7g8j | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-vggp-mrgc-7g8j) |
| filelock | 4.2.1 | CVE-2026-144386 | GHSA-x3f4-g3q6-f985 | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-x3f4-g3q6-f985) |
| filelock | 4.2.1 | CVE-2026-144387 | GHSA-j77v-qg7h-37qr | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-j77v-qg7h-37qr) |
| filelock | 4.2.1 | CVE-2026-144388 | GHSA-8f2v-28m2-26xx | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-8f2v-28m2-26xx) |
| filelock | 4.2.1 | CVE-2026-144389 | GHSA-6hxh-7x44-pwfg | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-6hxh-7x44-pwfg) |
| filelock | 4.2.1 | CVE-2026-144391 | GHSA-q5j8-xrw5-8mhf | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-q5j8-xrw5-8mhf) |
| filelock | 4.2.1 | CVE-2026-144392 | GHSA-f37p-fqrx-f498 | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-f37p-fqrx-f498) |
| filelock | 4.2.1 | CVE-2026-144393 | GHSA-jw9g-h6rh-jp8v | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-jw9g-h6rh-jp8v) |
| filelock | 4.2.1 | CVE-2026-144394 | GHSA-fff3-xpx8-wvvv | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-fff3-xpx8-wvvv) |
| filelock | 4.2.1 | CVE-2026-144395 | GHSA-22wc-j8c9-7gxg | < 4.3.0 | medium | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-22wc-j8c9-7gxg) |
| filelock | 4.2.1 | CVE-2026-144403 | GHSA-6w8w-m5rc-xhvp | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-6w8w-m5rc-xhvp) |
| filelock | 4.2.1 | CVE-2026-144404 | GHSA-qhq2-c99f-cqjv | < 4.3.0 | low | 4.3.0 | [Advisory](https://github.com/advisories/GHSA-qhq2-c99f-cqjv) |
| filelock | 4.2.1 | CVE-2026-144405 | GHSA-386w-3w6q-9c53 | >= 3.13.2, <= 4.2.11 | low | 4.2.12 | [Advisory](https://github.com/advisories/GHSA-386w-3w6q-9c53) |
