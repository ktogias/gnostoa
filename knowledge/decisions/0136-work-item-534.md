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

Required verification fails on the protected input `requirements/development.lock`. The tracked repair already has a candidate with a passing required check for the replacement. A standalone proposal on the unchanged input would inherit the failure.

## Decision

Review the pinned `requirements/development.lock` replacement updating `filelock` from `4.2.1` to `4.3.0` (resolving the required verification failure in run `47702283677`) together with this Decision in the same Change Request. Keep the replacement from the verified candidate byte for byte. Run the required checks again on the combined revision and require the repository Owner’s review for that revision. Decision 0112 governs merge admission; this Decision requests Owner approval for the `filelock` `4.2.1` to `4.3.0` replacement itself.

## Consequences

- If adopted, `requirements/development.lock` is updated to `filelock==4.3.0` and required verification is restored on the combined revision. If declined, the current input remains in place and required verification remains blocked until another admitted change repairs it.
- Review this draft together with the retained repair. Verification and Owner approval cover the same revision. The proposal grants no scope for other changes.
