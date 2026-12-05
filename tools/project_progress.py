"""Private, effect-free progress owner (Work Item #499).

Extracted from the project's S52 implementation. This module owns reconciliation
choices, not admission, persistence, transport or execution. References and source
identities are opaque; adapters authenticate and normalize observations.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from tools.agent_review_model import Ref
from tools.review_model import canonical_digest

Observation = float | int | str | None
ObservationOrder = tuple[str, int] | None


@dataclass(frozen=True)
class Source:
    category: str
    key: str | None
    fingerprint: str
    generation: str | None = None
    replaces_category: bool = False
    observed: ObservationOrder = None


def _newer(candidate: ObservationOrder, held: ObservationOrder) -> bool | None:
    """Compare acquirer order, returning None when the observations are incomparable."""
    if candidate is None or held is None or candidate[0] != held[0]:
        return None
    return candidate[1] > held[1]


def scope_identity(scope: Ref, origin: str | None = None) -> str:
    """Keep bound identity independent of attempts and unresolved origins distinct."""
    value: dict[str, str | None] = {"kind": scope.kind, "ref": scope.id or None}
    if not scope.id:
        if not origin or not origin.strip():
            raise ProgressError("unresolved_origin")
        value["origin"] = origin
    return canonical_digest(value)


def _already_held(source: Source, held: Sequence[Source]) -> bool:
    """Two absent generations prove nothing: then only the fingerprint does."""
    if source.generation is None:
        return any(
            s.generation is None and s.fingerprint == source.fingerprint for s in held
        )
    return any(s.generation == source.generation for s in held)


def _same_generation(left: Source, right: Source) -> bool:
    return (left.generation is None and right.generation is None) or (
        left.generation is not None and left.generation == right.generation
    )


def _advances_observation(candidate: ObservationOrder, held: ObservationOrder) -> bool:
    """Return True when candidate establishes or advances an observation order."""
    return candidate is not None and (held is None or _newer(candidate, held) is True)


def _held_category_needs_refresh(
    source: Source, same_category: Sequence[Source]
) -> bool:
    return any(
        s.fingerprint != source.fingerprint
        and _same_generation(source, s)
        and not _advances_observation(source.observed, s.observed)
        and not _newer(s.observed, source.observed)
        for s in same_category
    )


def _category_observation_outcome(
    source_observed: tuple[str, int], same_category: Sequence[Source]
) -> bool | None:
    comparisons = [
        True if s.observed is None else _newer(source_observed, s.observed)
        for s in same_category
    ]
    if any(comparison is None for comparison in comparisons):
        return None
    if all(comparisons):
        return True
    if all(_newer(s.observed, source_observed) is True for s in same_category):
        return False
    return None


def _category_update(source: Source, held: Sequence[Source]) -> bool | None:
    """True replaces the held category, False keeps it, None needs a refresh."""
    same_category = [s for s in held if s.category == source.category]
    if _already_held(source, same_category):
        if _held_category_needs_refresh(source, same_category):
            return None
        return False
    if source.observed is None:
        return None
    return _category_observation_outcome(source.observed, same_category)


def _duplicate(source: Source, held: Sequence[Source]) -> bool:
    return any(
        s.category == source.category
        and (
            (
                source.key
                and s.key == source.key
                and s.fingerprint == source.fingerprint
                and _same_generation(source, s)
            )
            or (not source.key and not s.key and s.fingerprint == source.fingerprint)
        )
        for s in held
    )


def _apply_same_key_update(
    source: Source, result: list[Source]
) -> tuple[list[Source], bool, bool, bool]:
    """Update or refresh a held same-key source when its evidence changes."""
    if not source.key:
        return result, False, False, False
    for index, held in enumerate(result):
        if held.category != source.category or held.key != source.key:
            continue
        if held.fingerprint == source.fingerprint and _same_generation(source, held):
            if _advances_observation(source.observed, held.observed):
                updated = list(result)
                updated[index] = source
                return updated, False, False, True
            return result, False, False, False
        if _newer(source.observed, held.observed) is True:
            updated = list(result)
            updated[index] = source
            return updated, True, False, True
        if _newer(held.observed, source.observed) is True:
            return result, False, False, True
        return result, False, True, True
    return result, False, False, False


def _advance(source: Source, held: Sequence[Source]) -> list[Source]:
    """A repeat of a held category source moves its observation order forward."""
    return [
        source
        if s.category == source.category
        and _already_held(source, [s])
        and _advances_observation(source.observed, s.observed)
        else s
        for s in held
    ]


def _apply_category_replacement(
    source: Source, result: list[Source]
) -> tuple[list[Source], bool, bool, bool]:
    """Handle replaces_category source; return (result, added, refresh, handled)."""
    update = _category_update(source, result)
    if update is False:
        advanced = _advance(source, result)
        if advanced == result:
            return result, False, False, True
        fingerprint_changed = any(
            a.fingerprint != b.fingerprint
            for a, b in zip(result, advanced, strict=True)
        )
        return advanced, fingerprint_changed, False, True
    if update is None:
        return result, False, True, True
    return [s for s in result if s.category != source.category], False, False, False


def merge_sources(
    current: Sequence[Source], additions: Sequence[Source]
) -> tuple[tuple[Source, ...], bool, bool]:
    result = list(current)
    added = False
    refresh = False
    for source in additions:
        if source.replaces_category:
            result, step_added, step_refresh, handled = _apply_category_replacement(
                source, result
            )
            added = added or step_added
            refresh = refresh or step_refresh
            if handled:
                continue
        result, step_added, step_refresh, handled = _apply_same_key_update(
            source, result
        )
        added = added or step_added
        refresh = refresh or step_refresh
        if handled:
            continue
        if _duplicate(source, result):
            continue
        result.append(source)
        added = True
    return tuple(result), added, refresh


def opening(status: str | None, added: bool) -> tuple[bool, bool]:
    """Return whether a scope returns/starts and whether new evidence rearms it."""
    created = status is None or status in ("MIGRATED", "SUPERSEDED")
    return created, added and status == "DISCHARGED"


def rearm_status(status: str) -> str:
    return "OPEN" if status == "DISCHARGED" else status


@dataclass(frozen=True)
class RequestStamp:
    key: str
    at: float
    carried: bool = False


def migrate_requests(
    previous: Sequence[RequestStamp], current: Sequence[RequestStamp]
) -> tuple[RequestStamp, ...]:
    by_key: dict[str, RequestStamp] = {
        r.key: RequestStamp(r.key, r.at, True) for r in previous
    }
    for r in current:
        by_key[r.key] = r
    return tuple(sorted(by_key.values(), key=lambda r: r.at))


def _is_finite_timestamp(value: float) -> bool:
    return abs(value) < float("inf")


def _has_monotonicity_violation(
    identity: Sequence[RequestStamp],
    all_requests: Sequence[RequestStamp],
    now: float,
    max_jitter_seconds: float,
) -> bool:
    if not _is_finite_timestamp(now):
        return True
    cutoff = now + max_jitter_seconds
    if any(not _is_finite_timestamp(r.at) or r.at > cutoff for r in identity):
        return True
    return any(
        not r.carried and (not _is_finite_timestamp(r.at) or r.at > cutoff)
        for r in all_requests
    )


def _identity_cap_reached(
    identity: Sequence[RequestStamp],
    now: float,
    window_seconds: float,
    per_identity: int,
) -> bool:
    # Bounded virtual evaluation: absorb jitter <= max_jitter_seconds
    return (
        sum((0.0 if r.at > now else now - r.at) < window_seconds for r in identity)
        >= per_identity
    )


def _daily_requests_used(
    all_requests: Sequence[RequestStamp], now: float
) -> int | None:
    try:
        day = datetime.fromtimestamp(now, UTC).date()
        return sum(
            not r.carried and datetime.fromtimestamp(min(r.at, now), UTC).date() == day
            for r in all_requests
        )
    except (OverflowError, OSError, ValueError):
        return None


def request_budget(
    identity: Sequence[RequestStamp],
    all_requests: Sequence[RequestStamp],
    now: float,
    *,
    per_identity: int = 3,
    window_seconds: float = 86400,
    daily_cap: int = 12,
    max_jitter_seconds: float = 5.0,
) -> str | None:
    if _has_monotonicity_violation(identity, all_requests, now, max_jitter_seconds):
        return "TIME_MONOTONICITY_HOLD"
    if _identity_cap_reached(identity, now, window_seconds, per_identity):
        return "IDENTITY_CAP"
    used = _daily_requests_used(all_requests, now)
    if used is None:
        return "TIME_MONOTONICITY_HOLD"
    return "DAILY_CAP" if used >= daily_cap else None


@dataclass(frozen=True)
class Transition:
    open: bool = True
    has_request: bool = False
    intent: bool = False
    changed: bool = False
    fate: str = "HOLD"
    reason: str = "OPENED"
    pending_refreshed: bool | None = None
    source_open: bool = False
    return_open: bool = False
    hold: str | None = None


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str


def _pending_ingress(state: Transition) -> Decision | None:
    """A changed pending ingress refreshes first; only a failed refresh asks again."""
    if state.pending_refreshed is None:
        return Decision("REFRESH_PENDING", state.reason)
    if state.pending_refreshed:
        return Decision("REFRESHED", state.reason)
    return None


def _settled(state: Transition) -> Decision | None:
    """What the held request already decides; None leaves the ask open."""
    if state.fate == "DISCHARGE" and not state.changed:
        return Decision("DISCHARGE", state.reason)
    if state.fate == "REEMIT":
        return Decision("REEMIT", state.reason)
    if state.changed and state.reason == "PENDING_INGRESS":
        return _pending_ingress(state)
    return None


def _asks(state: Transition) -> bool:
    if state.fate == "RETRY":
        return True
    return state.changed and (
        state.fate == "DISCHARGE"
        or state.reason in ("PENDING_INGRESS", "TAKEN", "LOST")
    )


def _ask(state: Transition, reason: str) -> Decision:
    if state.source_open:
        return Decision("HOLD", "SOURCE_OWNER_OPEN")
    if state.return_open:
        return Decision("HOLD", "SOURCE_RETURN_OPEN")
    return Decision("HELD", state.hold) if state.hold else Decision("REQUEST", reason)


def decide_transition(state: Transition) -> Decision:
    if not state.open:
        return Decision("HOLD", "ACCOUNTED")
    if state.intent:
        return Decision("REEMIT", state.reason)
    if not state.has_request:
        return _ask(state, "OPENED")
    settled = _settled(state)
    if settled is not None:
        return settled
    if not _asks(state):
        return Decision("HOLD", state.reason)
    return _ask(state, state.reason)


@dataclass(frozen=True)
class Citation:
    pointer: str
    digest: str
    observed_at: Observation


@dataclass(frozen=True)
class Read:
    pointer: str
    ref: Ref | None
    digest: str
    observed_at: Observation
    current: bool
    complete: bool
    attributes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Gate:
    key: str
    owner: str
    waiting: bool


@dataclass(frozen=True)
class Evaluation:
    scope: Ref | None
    reads: tuple[Read, ...]
    targets: tuple[Ref | None, ...]
    closed_targets: tuple[Ref, ...]
    frontier_complete: bool
    context_complete: bool
    gates: tuple[Gate, ...] = ()
    lineage: Citation | None = None


@dataclass(frozen=True)
class Result:
    mode: str
    valid_shape: bool = True
    evidence: tuple[Citation, ...] = ()
    assignment_index: int | None = None
    owner: str = ""
    reason: str = ""
    resume_key: str = ""
    need: tuple[str, ...] = ()


class ProgressError(ValueError):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _cited(
    evaluation: Evaluation, result: Result, *, lineage: bool = False
) -> tuple[Read, ...] | None:
    if not result.evidence:
        return None
    result_reads = []
    held: dict[str, Read] = {}
    for r in evaluation.reads:
        if r.pointer in held:
            return None
        held[r.pointer] = r
    for citation in result.evidence:
        if (
            lineage
            and evaluation.lineage is not None
            and citation == evaluation.lineage
        ):
            continue
        read = held.get(citation.pointer)
        if (
            read is None
            or not read.current
            or not read.complete
            or read.digest != citation.digest
            or read.observed_at != citation.observed_at
        ):
            return None
        result_reads.append(read)
    return tuple(result_reads)


def _covered(evaluation: Evaluation) -> bool:
    scope_read = evaluation.scope is not None and any(
        r.ref == evaluation.scope and r.current and r.complete for r in evaluation.reads
    )
    return scope_read and evaluation.frontier_complete and evaluation.context_complete


def _assigned_target(evaluation: Evaluation, result: Result) -> Ref | None:
    index = result.assignment_index
    if (
        not result.valid_shape
        or index is None
        or not 0 <= index < len(evaluation.targets)
    ):
        raise ProgressError("assignment_shape")
    target = evaluation.targets[index]
    if target is not None and target in evaluation.closed_targets:
        raise ProgressError("closed_target")
    return target


def _validate_assigned(evaluation: Evaluation, result: Result, covered: bool) -> None:
    target = _assigned_target(evaluation, result)
    cited = _cited(evaluation, result, lineage=True)
    if cited is None:
        raise ProgressError("scope_binding")
    if (
        not covered
        or not any(r.ref == evaluation.scope for r in cited)
        or target is None
        or not any(r.ref == target for r in cited)
    ):
        raise ProgressError("scope_binding")


def _validate_waiting(evaluation: Evaluation, result: Result) -> None:
    matching_gates = [g for g in evaluation.gates if g.key == result.resume_key]
    gate = matching_gates[0] if len(matching_gates) == 1 else None
    if (
        not result.valid_shape
        or not result.owner.strip()
        or not result.reason.strip()
        or not result.resume_key.strip()
        or gate is None
        or not gate.waiting
        or gate.owner != result.owner
    ):
        raise ProgressError("waiting")


def _validate_refresh(result: Result, covered: bool) -> None:
    if (
        not result.valid_shape
        or not result.reason.strip()
        or any(not item.strip() for item in result.need)
        or (covered and not result.need)
    ):
        raise ProgressError("refresh")


def _validate_quiescent(evaluation: Evaluation, result: Result, covered: bool) -> None:
    cited = _cited(evaluation, result)
    open_targets = any(
        t is None or t not in evaluation.closed_targets for t in evaluation.targets
    )
    if (
        not result.valid_shape
        or cited is None
        or not covered
        or open_targets
        or any(g.waiting for g in evaluation.gates)
        or not any(r.ref == evaluation.scope for r in cited)
        or any(not any(r.ref == t for r in cited) for t in evaluation.targets)
    ):
        raise ProgressError("quiescence")


def validate_result(evaluation: Evaluation, result: Result) -> None:
    """The same captured-evidence contract is used at intake and before egress."""
    covered = _covered(evaluation)
    if result.mode == "ASSIGNED":
        _validate_assigned(evaluation, result, covered)
    elif result.mode == "WAITING":
        _validate_waiting(evaluation, result)
    elif result.mode == "REFRESH":
        _validate_refresh(result, covered)
    elif result.mode == "QUIESCENT":
        _validate_quiescent(evaluation, result, covered)
    else:
        raise ProgressError("result_mode")


def _read_ready(read: Read | None) -> bool:
    return read is not None and read.current and read.complete


def _read_changed(before: Read, after: Read) -> bool:
    return (
        before.digest != after.digest
        or before.ref != after.ref
        or before.observed_at != after.observed_at
        or before.attributes != after.attributes
    )


def source_changes(
    captured: Sequence[Read], fresh: Sequence[Read]
) -> tuple[str, str] | None:
    current: dict[str, Read] = {}
    for fresh_read in fresh:
        if fresh_read.pointer in current:
            return "SOURCE_PENDING", fresh_read.pointer
        current[fresh_read.pointer] = fresh_read
    captured_pointers: set[str] = set()
    for r in captured:
        if r.pointer in captured_pointers:
            return "SOURCE_PENDING", r.pointer
        captured_pointers.add(r.pointer)
    for fresh_read in fresh:
        if fresh_read.pointer not in captured_pointers:
            kind = "REPAIR_PENDING" if _read_ready(fresh_read) else "SOURCE_PENDING"
            return kind, fresh_read.pointer
    for before in captured:
        after = current.get(before.pointer)
        if after is None or not _read_ready(before) or not _read_ready(after):
            return "SOURCE_PENDING", before.pointer
        if _read_changed(before, after):
            return "REPAIR_PENDING", before.pointer
    return None


@dataclass(frozen=True)
class ResumeGate:
    subject: Ref
    revision: str
    mode: str
    at: float
    sequence: int = 0


@dataclass(frozen=True)
class ResumeFact:
    subject: Ref
    revision: str
    material: str
    observed_at: float
    provider_at: float | None
    sequence: int
    mode: str
    advances: bool


def gate_resume(
    gate: ResumeGate, fact: ResumeFact, now: float, seen: Sequence[str] = ()
) -> bool:
    if (
        not fact.material
        or fact.material in seen
        or fact.subject != gate.subject
        or fact.revision != gate.revision
        or fact.mode != gate.mode
        or not (gate.at < fact.observed_at <= now)
        or not fact.advances
    ):
        return False
    if gate.mode == "decision":
        return (
            fact.provider_at is not None
            and gate.at < fact.provider_at <= fact.observed_at
        )
    if gate.mode == "source":
        if fact.sequence > gate.sequence:
            return True
        if fact.sequence == gate.sequence:
            return (
                fact.provider_at is not None
                and gate.at < fact.provider_at <= fact.observed_at
            )
    return False
