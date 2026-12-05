"""Private progress owner: behavior, opaque identities and effect-free decisions."""

from __future__ import annotations

import ast
import unittest
from dataclasses import replace
from pathlib import Path

from tools import project_progress as p
from tools.agent_review_model import Ref


class ProgressOwnerTests(unittest.TestCase):
    def test_opaque_scope_identity_preserves_bound_and_unresolved_history(self) -> None:
        ref = Ref("ticket", "opaque/A-7")
        self.assertEqual(p.scope_identity(ref), p.scope_identity(ref, "ignored"))
        self.assertNotEqual(
            p.scope_identity(Ref("ticket", ""), "a"),
            p.scope_identity(Ref("ticket", ""), "b"),
        )

    def test_sources_deduplicate_and_replace_only_the_selected_generation(self) -> None:
        old = p.Source("selection", None, "old", "g1", True, ("reader", 1))
        completion = p.Source("completion", "opaque-key", "event")
        new = p.Source("selection", None, "new", "g2", True, ("reader", 2))
        merged, added, pending = p.merge_sources((old, completion), (new, completion))
        self.assertTrue(added)
        self.assertFalse(pending)
        self.assertEqual(merged, (completion, new))
        self.assertEqual(
            p.merge_sources(merged, (new, completion)), (merged, False, False)
        )

    def test_late_older_scope_generation_does_not_replace_or_rearm(self) -> None:
        old = p.Source("scope", None, "old", "g1", True, ("reader-a", 1))
        held = p.Source("scope", None, "newer", "g2", True, ("reader-a", 2))
        current, added, pending = p.merge_sources((), (held,))
        self.assertTrue(added)
        self.assertFalse(pending)
        current, added, pending = p.merge_sources(current, (old,))
        self.assertFalse(added)
        self.assertFalse(pending)
        self.assertEqual(current, (held,))
        self.assertEqual(p.opening("DISCHARGED", added), (False, False))

    def test_newer_observation_accepts_a_legitimate_generation_reversion(self) -> None:
        first = p.Source("scope", None, "g1", "g1", True, ("reader-a", 1))
        second = p.Source("scope", None, "g2", "g2", True, ("reader-a", 2))
        reverted = p.Source("scope", None, "g1-again", "g1", True, ("reader-a", 3))
        current, added, pending = p.merge_sources((), (first,))
        self.assertTrue(added)
        self.assertFalse(pending)
        current, added, pending = p.merge_sources(current, (second,))
        self.assertTrue(added)
        self.assertFalse(pending)
        current, added, pending = p.merge_sources(current, (reverted,))
        self.assertTrue(added)
        self.assertFalse(pending)
        self.assertEqual(current, (reverted,))

    def test_missing_or_incomparable_observation_requests_refresh(self) -> None:
        held = p.Source("scope", None, "held", "g2", True, ("reader-a", 2))
        missing = p.Source("scope", None, "missing", "g1", True)
        other_epoch = p.Source("scope", None, "other", "g1", True, ("reader-b", 3))
        equal_order_conflict = p.Source(
            "scope", None, "equal", "g1", True, ("reader-a", 2)
        )
        equal_gen_equal_order_conflict = p.Source(
            "scope", None, "equal-same-gen", "g2", True, ("reader-a", 2)
        )
        for incoming in (
            missing,
            other_epoch,
            equal_order_conflict,
            equal_gen_equal_order_conflict,
        ):
            with self.subTest(incoming=incoming):
                current, added, pending = p.merge_sources((held,), (incoming,))
                self.assertFalse(added)
                self.assertTrue(pending)
                self.assertEqual(current, (held,))

    def test_dirty_disposition_never_discharges_and_intent_reemits_same_key(
        self,
    ) -> None:
        self.assertEqual(
            p.decide_transition(
                p.Transition(has_request=True, fate="DISCHARGE", changed=True)
            ).action,
            "REQUEST",
        )
        self.assertEqual(
            p.decide_transition(
                p.Transition(has_request=True, intent=True, hold="IDENTITY_CAP")
            ).action,
            "REEMIT",
        )
        self.assertEqual(
            p.decide_transition(
                p.Transition(has_request=True, fate="DISCHARGE")
            ).action,
            "DISCHARGE",
        )

    def test_pending_refresh_and_actual_source_owner_have_no_added_grace(self) -> None:
        state = p.Transition(
            has_request=True, changed=True, fate="HOLD", reason="PENDING_INGRESS"
        )
        self.assertEqual(p.decide_transition(state).action, "REFRESH_PENDING")
        self.assertEqual(
            p.decide_transition(replace(state, pending_refreshed=True)).action,
            "REFRESHED",
        )
        self.assertEqual(
            p.decide_transition(replace(state, pending_refreshed=False)).action,
            "REQUEST",
        )
        source_hold = p.decide_transition(p.Transition(source_open=True))
        self.assertEqual(
            (source_hold.action, source_hold.reason), ("HOLD", "SOURCE_OWNER_OPEN")
        )
        return_hold = p.decide_transition(p.Transition(return_open=True))
        self.assertEqual(
            (return_hold.action, return_hold.reason), ("HOLD", "SOURCE_RETURN_OPEN")
        )

    def test_rolling_identity_and_daily_budget_preserve_real_reset(self) -> None:
        now = 1_800_000_000.0
        stamps = tuple(p.RequestStamp(str(n), now - n) for n in (1, 2, 3))
        self.assertEqual(p.request_budget(stamps, stamps, now), "IDENTITY_CAP")
        self.assertIsNone(p.request_budget(stamps, stamps, now + 86401))
        carried = tuple(p.RequestStamp(str(n), now - n, True) for n in (1, 2, 3))
        self.assertIsNone(p.request_budget((), carried, now, daily_cap=1))

    def test_future_dated_stamps_hold_request_budget(self) -> None:
        now = 1_800_000_000.0
        past = (p.RequestStamp("a", now - 1), p.RequestStamp("b", now - 2))
        future = p.RequestStamp("c", now + 60)
        self.assertEqual(
            p.request_budget((*past, future), (*past, future), now),
            "TIME_MONOTONICITY_HOLD",
        )
        third = p.RequestStamp("d", now - 3)
        self.assertEqual(
            p.request_budget((*past, third, future), (*past, third, future), now),
            "TIME_MONOTONICITY_HOLD",
        )

    def test_future_stamp_in_other_identity_holds_request_budget(
        self,
    ) -> None:
        now = 1_800_000_000.0
        future = (p.RequestStamp("a", now + 60),)
        self.assertEqual(
            p.request_budget((), future, now, daily_cap=2), "TIME_MONOTONICITY_HOLD"
        )
        past = (p.RequestStamp("b", now - 60),)
        self.assertEqual(p.request_budget((), past, now, daily_cap=1), "DAILY_CAP")

    def test_far_future_stamp_in_other_identity_holds_store(
        self,
    ) -> None:
        now = 1_800_000_000.0
        future = (p.RequestStamp("a", now + 86400 * 365),)
        self.assertEqual(
            p.request_budget((), future, now, daily_cap=2), "TIME_MONOTONICITY_HOLD"
        )

    def test_characterization_jitter_stamps_count_toward_identity_cap_and_skew_holds(
        self,
    ) -> None:
        now = 1_800_000_000.0
        # Stamps within jitter (<=5s) are clamped to now for evaluation and count toward identity cap
        jitter = tuple(p.RequestStamp(str(n), now + 1.0) for n in (1, 2, 3))
        self.assertEqual(
            p.request_budget(jitter, jitter, now, daily_cap=100), "IDENTITY_CAP"
        )
        # Stamps beyond jitter trigger TIME_MONOTONICITY_HOLD
        future = tuple(p.RequestStamp(str(n), now + 10.0 + n) for n in (1, 2, 3))
        self.assertEqual(
            p.request_budget(future, future, now, daily_cap=100),
            "TIME_MONOTONICITY_HOLD",
        )

    def test_future_stamps_absorb_jitter_and_fail_closed_on_large_skew(
        self,
    ) -> None:
        now = 1_800_000_000.0
        # Absorbs jitter <= 5.0s: evaluate virtually within window
        jitter = tuple(p.RequestStamp(str(n), now + 3.0) for n in (1, 2, 3))
        self.assertEqual(p.request_budget(jitter, jitter, now), "IDENTITY_CAP")

        # Gross forward skew > 5.0s: fail closed with explicit monotonic hold
        skew = tuple(p.RequestStamp(str(n), now + 60.0) for n in (1, 2, 3))
        self.assertEqual(p.request_budget(skew, skew, now), "TIME_MONOTONICITY_HOLD")

    def test_future_stamps_exact_threshold_and_carried_exclusion(self) -> None:
        # 2027-01-15 08:00:00 UTC = 1_800_000_000
        now = 1_800_000_000.0
        # Exact threshold test: 5.0s jitter absorbed, 5.001s skew holds
        exact_border = (p.RequestStamp("1", now + 5.0),)
        self.assertIsNone(p.request_budget(exact_border, exact_border, now))

        over_border = (p.RequestStamp("1", now + 5.001),)
        self.assertEqual(
            p.request_budget(over_border, over_border, now),
            "TIME_MONOTONICITY_HOLD",
        )

        # Carried stamps excluded from daily cap even if jittered
        carried_jitter = (p.RequestStamp("1", now + 2.0, carried=True),)
        self.assertIsNone(p.request_budget((), carried_jitter, now, daily_cap=1))

        # Non-carried jittered stamp within same UTC day counts towards daily cap
        non_carried = (p.RequestStamp("1", now + 2.0, carried=False),)
        self.assertEqual(
            p.request_budget((), non_carried, now, daily_cap=1),
            "DAILY_CAP",
        )

    def test_characterization_unordered_first_scope_source_requests_refresh(
        self,
    ) -> None:
        # Nothing held and no ordering: fail closed, ask for a refresh, add nothing.
        source = p.Source("scope", "k", "fp", "gen", True, None)
        merged, added, refresh = p.merge_sources((), (source,))
        self.assertEqual((merged, added, refresh), ((), False, True))

    @staticmethod
    def evaluation() -> p.Evaluation:
        ref = Ref("ticket", "opaque-A")
        read = p.Read("source-A", ref, "digest-A", 20.0, True, True)
        return p.Evaluation(ref, (read,), (ref,), (), True, True)

    def test_result_assignment_requires_scope_and_target_reads(self) -> None:
        evaluation = self.evaluation()
        result = p.Result(
            "ASSIGNED",
            evidence=(p.Citation("source-A", "digest-A", 20.0),),
            assignment_index=0,
        )
        p.validate_result(evaluation, result)
        scope = Ref("ticket", "scope/opaque-A")
        target = Ref("ticket", "target/opaque-B")
        distinct = p.Evaluation(
            scope,
            (
                p.Read("scope-source", scope, "scope-digest", 20.0, True, True),
                p.Read("target-source", target, "target-digest", 20.0, True, True),
            ),
            (target,),
            (),
            True,
            True,
        )
        bound = p.Result(
            "ASSIGNED",
            assignment_index=0,
            evidence=(
                p.Citation("scope-source", "scope-digest", 20.0),
                p.Citation("target-source", "target-digest", 20.0),
            ),
        )
        p.validate_result(distinct, bound)
        for missing in ("scope", "target"):
            # The remaining citation is valid and captured; only this binding is absent.
            evidence = bound.evidence[1:] if missing == "scope" else bound.evidence[:1]
            unbound = replace(bound, evidence=evidence)
            with (
                self.subTest(missing=missing),
                self.assertRaisesRegex(p.ProgressError, "scope_binding"),
            ):
                p.validate_result(distinct, unbound)
        lineage = p.Citation("lineage", "d", None)
        lineage_only = p.Result("ASSIGNED", evidence=(lineage,), assignment_index=0)
        # The cited lineage is exempt from the read check, yet it binds no scope.
        for reads in ((), evaluation.reads):
            cited_lineage = p.Evaluation(
                evaluation.scope,
                reads,
                evaluation.targets,
                (),
                True,
                True,
                lineage=lineage,
            )
            with (
                self.subTest(reads=len(reads)),
                self.assertRaisesRegex(p.ProgressError, "scope_binding"),
            ):
                p.validate_result(cited_lineage, lineage_only)
        # Beside the scope and target read, the same lineage citation is accepted ...
        with_read = replace(result, evidence=(*result.evidence, lineage))
        p.validate_result(replace(evaluation, lineage=lineage), with_read)
        # ... and without the evaluation's lineage it is an unheld citation.
        with self.assertRaisesRegex(p.ProgressError, "scope_binding"):
            p.validate_result(evaluation, with_read)

    def test_quiescence_and_refresh_are_distinct_and_empty_is_never_progress(
        self,
    ) -> None:
        evaluation = self.evaluation()
        empty = p.Result("")
        with self.assertRaises(p.ProgressError):
            p.validate_result(evaluation, empty)
        needless = p.Result("REFRESH", reason="need evidence")
        with self.assertRaisesRegex(p.ProgressError, "refresh"):
            p.validate_result(evaluation, needless)
        p.validate_result(
            evaluation, p.Result("REFRESH", reason="another source", need=("other",))
        )
        quiescent_result = p.Result(
            "QUIESCENT", evidence=(p.Citation("source-A", "digest-A", 20.0),)
        )
        with self.assertRaisesRegex(p.ProgressError, "quiescence"):
            p.validate_result(evaluation, quiescent_result)
        quiescent_eval = replace(
            evaluation,
            closed_targets=(evaluation.scope,) if evaluation.scope is not None else (),
        )
        p.validate_result(quiescent_eval, quiescent_result)
        gated_eval = replace(
            quiescent_eval,
            gates=(p.Gate("issue-1", "WAIT", True),),
        )
        with self.assertRaisesRegex(p.ProgressError, "quiescence"):
            p.validate_result(gated_eval, quiescent_result)

    def test_changed_or_missing_egress_source_cannot_reuse_the_plan(self) -> None:
        before = self.evaluation().reads[0]
        self.assertIsNone(p.source_changes((before,), (before,)))
        missing = p.source_changes((before,), ())
        assert missing is not None
        self.assertEqual(missing[0], "SOURCE_PENDING")
        changed = p.Read("source-A", before.ref, "other", 30.0, True, True)
        difference = p.source_changes((before,), (changed,))
        assert difference is not None
        self.assertEqual(difference[0], "REPAIR_PENDING")
        added_read = p.Read("source-B", before.ref, "new-digest", 30.0, True, True)
        added = p.source_changes((before,), (before, added_read))
        assert added is not None
        self.assertEqual(added, ("REPAIR_PENDING", "source-B"))

    def test_core_has_no_host_provider_or_executor_dependencies(self) -> None:
        source = (
            Path(__file__).parents[1] / "tools" / "project_progress.py"
        ).read_text()
        tree = ast.parse(source)
        allowed = {
            "__future__",
            "collections.abc",
            "dataclasses",
            "datetime",
            "tools.agent_review_model",
            "tools.review_model",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                self.assertLessEqual({entry.name for entry in node.names}, allowed)
            elif isinstance(node, ast.ImportFrom):
                self.assertIsNotNone(node.module)
                self.assertIn(node.module, allowed)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, {"open", "exec", "eval", "__import__"})

    def test_merge_sources_advance_updates_observed_and_fingerprint_on_same_generation(
        self,
    ) -> None:
        held = (
            p.Source("scope", "k", "fp-1", "gen-1", True, ("acq", 1)),
            p.Source("other", "o", "fp-o", "gen-o", False, ("acq", 1)),
        )
        # Same generation, newer observation order: updates observed & fingerprint, added=True
        newer_same_gen = p.Source("scope", "k", "fp-2", "gen-1", True, ("acq", 2))
        merged, added, refresh = p.merge_sources(held, (newer_same_gen,))
        self.assertTrue(added)
        self.assertFalse(refresh)
        self.assertEqual(merged[0].observed, ("acq", 2))
        self.assertEqual(merged[0].fingerprint, "fp-2")
        self.assertEqual(merged[1], held[1])

        # Same generation, older or equal observation order: keeps held unchanged
        older_same_gen = p.Source("scope", "k", "fp-0", "gen-1", True, ("acq", 1))
        merged2, added2, refresh2 = p.merge_sources(merged, (older_same_gen,))
        self.assertFalse(added2)
        self.assertFalse(refresh2)
        self.assertEqual(merged2[0].fingerprint, "fp-2")

    def test_merge_sources_advance_unchanged_fingerprint_does_not_add(
        self,
    ) -> None:
        held = (
            p.Source("scope", "k", "fp-1", "gen-1", True, ("acq", 1)),
            p.Source("other", "o", "fp-o", "gen-o", False, ("acq", 1)),
        )
        same_fp_newer_obs = p.Source("scope", "k", "fp-1", "gen-1", True, ("acq", 2))
        merged, added, refresh = p.merge_sources(held, (same_fp_newer_obs,))
        self.assertFalse(added)
        self.assertFalse(refresh)
        self.assertEqual(merged[0].observed, ("acq", 2))
        self.assertEqual(merged[0].fingerprint, "fp-1")
        self.assertEqual(merged[1], held[1])

    def test_rearm_status_and_migrate_requests(self) -> None:
        self.assertEqual(p.rearm_status("DISCHARGED"), "OPEN")
        self.assertEqual(p.rearm_status("OPEN"), "OPEN")
        self.assertEqual(p.rearm_status("CLOSED"), "CLOSED")

        prev = (p.RequestStamp("a", 20.0, carried=False),)
        curr = (p.RequestStamp("b", 10.0, carried=False),)
        migrated = p.migrate_requests(prev, curr)
        self.assertEqual(
            migrated,
            (
                p.RequestStamp("b", 10.0, carried=False),
                p.RequestStamp("a", 20.0, carried=True),
            ),
        )

    def test_validate_waiting_requires_non_empty_resume_key_and_matching_gate(
        self,
    ) -> None:
        ref = Ref("ticket", "opaque-A")
        # Uncovered evaluation still allows valid WAITING when gate matches
        uncovered_eval = p.Evaluation(
            scope=ref,
            reads=(),
            targets=(),
            closed_targets=(),
            frontier_complete=False,
            context_complete=False,
            gates=(p.Gate("gate-1", waiting=True, owner="owner-A"),),
        )
        p.validate_result(
            uncovered_eval,
            p.Result(
                "WAITING",
                owner="owner-A",
                reason="waiting on gate",
                resume_key="gate-1",
            ),
        )

        # Empty/whitespace resume_key is rejected even if a gate has empty key
        empty_key_eval = p.Evaluation(
            scope=ref,
            reads=(),
            targets=(),
            closed_targets=(),
            frontier_complete=False,
            context_complete=False,
            gates=(p.Gate("", waiting=True, owner="owner-A"),),
        )
        with self.assertRaises(p.ProgressError):
            p.validate_result(
                empty_key_eval,
                p.Result(
                    "WAITING",
                    owner="owner-A",
                    reason="waiting on gate",
                    resume_key="   ",
                ),
            )

        # Non-waiting gate or mismatched owner is rejected
        closed_gate_eval = p.Evaluation(
            scope=ref,
            reads=(),
            targets=(),
            closed_targets=(),
            frontier_complete=False,
            context_complete=False,
            gates=(p.Gate("gate-1", waiting=False, owner="owner-A"),),
        )
        with self.assertRaises(p.ProgressError):
            p.validate_result(
                closed_gate_eval,
                p.Result(
                    "WAITING",
                    owner="owner-A",
                    reason="waiting on gate",
                    resume_key="gate-1",
                ),
            )
        mismatched_owner_eval = replace(
            closed_gate_eval,
            gates=(p.Gate("gate-1", waiting=True, owner="owner-B"),),
        )
        with self.assertRaises(p.ProgressError):
            p.validate_result(
                mismatched_owner_eval,
                p.Result(
                    "WAITING",
                    owner="owner-A",
                    reason="waiting on gate",
                    resume_key="gate-1",
                ),
            )

    def test_gate_resume_decision_and_source_modes(self) -> None:
        ref = Ref("ticket", "opaque-A")
        dec_gate = p.ResumeGate(ref, "rev-1", "decision", at=100.0, sequence=5)
        valid_dec = p.ResumeFact(
            ref,
            "rev-1",
            "mat-1",
            observed_at=120.0,
            provider_at=110.0,
            sequence=0,
            mode="decision",
            advances=True,
        )
        self.assertTrue(p.gate_resume(dec_gate, valid_dec, now=120.0))
        self.assertFalse(p.gate_resume(dec_gate, valid_dec, now=120.0, seen=("mat-1",)))
        self.assertFalse(
            p.gate_resume(
                dec_gate,
                p.ResumeFact(ref, "rev-1", "mat-1", 120.0, None, 0, "decision", True),
                now=120.0,
            )
        )
        # provider_at <= gate.at or > observed_at fails
        self.assertFalse(
            p.gate_resume(
                dec_gate,
                p.ResumeFact(ref, "rev-1", "mat-1", 120.0, 100.0, 0, "decision", True),
                now=120.0,
            )
        )
        self.assertFalse(
            p.gate_resume(
                dec_gate,
                p.ResumeFact(ref, "rev-1", "mat-1", 120.0, 121.0, 0, "decision", True),
                now=120.0,
            )
        )

        src_gate = p.ResumeGate(ref, "rev-1", "source", at=100.0, sequence=5)
        # Higher sequence succeeds even without provider_at
        self.assertTrue(
            p.gate_resume(
                src_gate,
                p.ResumeFact(ref, "rev-1", "mat-2", 120.0, None, 6, "source", True),
                now=120.0,
            )
        )
        # Equal sequence requires valid provider_at bounds
        self.assertTrue(
            p.gate_resume(
                src_gate,
                p.ResumeFact(ref, "rev-1", "mat-2", 120.0, 105.0, 5, "source", True),
                now=120.0,
            )
        )
        self.assertFalse(
            p.gate_resume(
                src_gate,
                p.ResumeFact(ref, "rev-1", "mat-2", 120.0, None, 5, "source", True),
                now=120.0,
            )
        )
        # Lower sequence fails
        self.assertFalse(
            p.gate_resume(
                src_gate,
                p.ResumeFact(ref, "rev-1", "mat-2", 120.0, 110.0, 4, "source", True),
                now=120.0,
            )
        )

    def test_review_thread_edge_cases(self) -> None:
        # Cross-category same fingerprint does not suppress addition
        cat_a = p.Source(
            "cat-a", "k1", "fp-shared", generation="g1", observed=("acq", 10)
        )
        cat_b = p.Source(
            "cat-b",
            "k2",
            "fp-shared",
            generation="g2",
            observed=("acq", 10),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((cat_a,), (cat_b,))
        self.assertTrue(added)
        self.assertFalse(refresh)
        self.assertEqual(len(merged), 2)

        # migrate_requests deduplicates by key, preferring current
        migrated = p.migrate_requests(
            (p.RequestStamp("k1", 10.0), p.RequestStamp("k2", 20.0)),
            (p.RequestStamp("k2", 30.0),),
        )
        self.assertEqual(
            migrated,
            (
                p.RequestStamp("k1", 10.0, carried=True),
                p.RequestStamp("k2", 30.0, carried=False),
            ),
        )

        # Finite timestamp outside datetime range returns TIME_MONOTONICITY_HOLD
        self.assertEqual(
            p.request_budget((), (), 1e20),
            "TIME_MONOTONICITY_HOLD",
        )

    def test_incomparable_same_generation_requests_refresh(self) -> None:
        held = p.Source(
            "cat-a",
            "k1",
            "fp-old",
            generation="g1",
            observed=("reader-a", 1),
            replaces_category=True,
        )
        incoming = p.Source(
            "cat-a",
            "k1",
            "fp-changed",
            generation="g1",
            observed=("reader-b", 2),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((held,), (incoming,))
        self.assertEqual(merged, (held,))
        self.assertFalse(added)
        self.assertTrue(refresh)

    def test_duplicate_scoped_to_category_for_non_replacing_sources(self) -> None:
        s1 = p.Source("cat-a", "k1", "fp-shared", replaces_category=False)
        s2 = p.Source("cat-b", "k2", "fp-shared", replaces_category=False)
        merged, added, refresh = p.merge_sources((s1,), (s2,))
        self.assertEqual(merged, (s1, s2))
        self.assertTrue(added)
        self.assertFalse(refresh)

    def test_same_category_distinct_keys_sharing_fingerprint_not_duplicate(
        self,
    ) -> None:
        s1 = p.Source("cat-a", "k1", "fp-shared", replaces_category=False)
        s2 = p.Source("cat-a", "k2", "fp-shared", replaces_category=False)
        merged, added, refresh = p.merge_sources((s1,), (s2,))
        self.assertEqual(merged, (s1, s2))
        self.assertTrue(added)
        self.assertFalse(refresh)

    def test_ordered_refresh_replaces_unordered_same_generation_same_fingerprint(
        self,
    ) -> None:
        held = p.Source(
            "cat-a", "k1", "fp1", generation="g1", observed=None, replaces_category=True
        )
        ordered = p.Source(
            "cat-a",
            "k1",
            "fp1",
            generation="g1",
            observed=("reader", 3),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((held,), (ordered,))
        self.assertEqual(merged, (ordered,))
        self.assertFalse(added)
        self.assertFalse(refresh)

        stale = p.Source(
            "cat-a",
            "k1",
            "fp2",
            generation="g2",
            observed=("reader", 2),
            replaces_category=True,
        )
        merged_after, added_after, refresh_after = p.merge_sources(merged, (stale,))
        self.assertEqual(merged_after, (ordered,))
        self.assertFalse(added_after)
        self.assertFalse(refresh_after)

    def test_ordered_refresh_replaces_unordered_same_generation_changed_fingerprint(
        self,
    ) -> None:
        held = p.Source(
            "cat-a", "k1", "fp1", generation="g1", observed=None, replaces_category=True
        )
        ordered = p.Source(
            "cat-a",
            "k1",
            "fp2",
            generation="g1",
            observed=("reader", 3),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((held,), (ordered,))
        self.assertEqual(merged, (ordered,))
        self.assertTrue(added)
        self.assertFalse(refresh)

    def test_non_replacing_ordered_repeat_establishes_watermark(self) -> None:
        held = p.Source(
            "cat-a",
            "k1",
            "fp1",
            generation="g1",
            observed=None,
            replaces_category=False,
        )
        ordered_repeat = p.Source(
            "cat-a",
            "k1",
            "fp1",
            generation="g1",
            observed=("reader", 1),
            replaces_category=False,
        )
        merged, added, refresh = p.merge_sources((held,), (ordered_repeat,))
        self.assertEqual(merged, (ordered_repeat,))
        self.assertFalse(added)
        self.assertFalse(refresh)

        newer_evidence = p.Source(
            "cat-a",
            "k1",
            "fp2",
            generation="g1",
            observed=("reader", 2),
            replaces_category=False,
        )
        merged_after, added_after, refresh_after = p.merge_sources(
            merged, (newer_evidence,)
        )
        self.assertEqual(merged_after, (newer_evidence,))
        self.assertTrue(added_after)
        self.assertFalse(refresh_after)

    def test_merge_sources_advance_updates_key_on_same_generation(self) -> None:
        held = p.Source(
            "cat-a",
            "k-old",
            "fp-1",
            generation="g1",
            observed=("reader", 1),
            replaces_category=True,
        )
        newer = p.Source(
            "cat-a",
            "k-new",
            "fp-2",
            generation="g1",
            observed=("reader", 2),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((held,), (newer,))
        self.assertEqual(merged, (newer,))
        self.assertTrue(added)
        self.assertFalse(refresh)

    def test_merge_sources_ordered_refresh_replaces_unordered_held_source(self) -> None:
        unordered = p.Source("cat-a", "k1", "fp-1", generation="g1", observed=None)
        ordered = p.Source(
            "cat-a",
            "k2",
            "fp-2",
            generation="g2",
            observed=("reader", 1),
            replaces_category=True,
        )
        merged, added, refresh = p.merge_sources((unordered,), (ordered,))
        self.assertEqual(merged, (ordered,))
        self.assertTrue(added)
        self.assertFalse(refresh)

    def test_merge_sources_same_key_changed_evidence_updates_or_refreshes(
        self,
    ) -> None:
        held = p.Source(
            "cat-a",
            "k1",
            "fp-1",
            generation="g1",
            observed=("reader", 1),
            replaces_category=False,
        )
        newer = p.Source(
            "cat-a",
            "k1",
            "fp-2",
            generation="g2",
            observed=("reader", 2),
            replaces_category=False,
        )
        merged, added, refresh = p.merge_sources((held,), (newer,))
        self.assertEqual(merged, (newer,))
        self.assertTrue(added)
        self.assertFalse(refresh)

        incomparable = p.Source(
            "cat-a",
            "k1",
            "fp-3",
            generation="g3",
            observed=None,
            replaces_category=False,
        )
        merged2, added2, refresh2 = p.merge_sources(merged, (incomparable,))
        self.assertEqual(merged2, (newer,))
        self.assertFalse(added2)
        self.assertTrue(refresh2)

    def test_carried_far_future_stamp_in_other_identity_does_not_hold(self) -> None:
        now = 1_700_000_000.0
        foreign_carried = (
            p.RequestStamp("other", now + 86400.0 * 365.0, carried=True),
        )
        self.assertIsNone(p.request_budget((), foreign_carried, now, daily_cap=2))

    def test_source_changes_detects_observed_at_only_change(self) -> None:
        before = p.Read(
            "issue",
            None,
            "sha256:aaa",
            observed_at="2026-11-29T00:00:00Z",
            current=True,
            complete=True,
        )
        after = p.Read(
            "issue",
            None,
            "sha256:aaa",
            observed_at="2026-11-29T01:00:00Z",
            current=True,
            complete=True,
        )
        self.assertEqual(
            p.source_changes((before,), (after,)), ("REPAIR_PENDING", "issue")
        )

    def test_assigned_result_rejects_lineage_citation_with_uncaptured_observed_at(
        self,
    ) -> None:
        scope_ref = Ref("issue", "14")
        target_ref = Ref("issue", "499")
        scope_read = p.Read("scope", scope_ref, "d1", None, current=True, complete=True)
        target_read = p.Read(
            "target", target_ref, "d2", None, current=True, complete=True
        )
        lineage = p.Citation("lineage", "d", "2026-11-29T00:00:00Z")
        evaluation = p.Evaluation(
            scope=scope_ref,
            reads=(scope_read, target_read),
            frontier_complete=True,
            context_complete=True,
            targets=(target_ref,),
            closed_targets=(),
            lineage=lineage,
        )
        valid_result = p.Result(
            "ASSIGNED",
            evidence=(
                p.Citation("scope", "d1", None),
                p.Citation("target", "d2", None),
                lineage,
            ),
            assignment_index=0,
        )
        p.validate_result(evaluation, valid_result)
        tampered_lineage = replace(lineage, observed_at="2026-11-29T01:00:00Z")
        invalid_result = replace(
            valid_result,
            evidence=(
                p.Citation("scope", "d1", None),
                p.Citation("target", "d2", None),
                tampered_lineage,
            ),
        )
        with self.assertRaises(p.ProgressError):
            p.validate_result(evaluation, invalid_result)

    def test_source_changes_rejects_conflicting_fresh_reads_in_either_order(
        self,
    ) -> None:
        before = p.Read("issue", None, "sha256:aaa", None, current=True, complete=True)
        changed = p.Read("issue", None, "sha256:bbb", None, current=True, complete=True)
        for fresh in ((changed, before), (before, changed)):
            with self.subTest(fresh=fresh):
                self.assertEqual(
                    p.source_changes((before,), fresh), ("SOURCE_PENDING", "issue")
                )

    def test_source_changes_detects_duplicate_key_attribute_change(self) -> None:
        before = p.Read(
            "issue",
            None,
            "sha256:aaa",
            None,
            current=True,
            complete=True,
            attributes=(("k", "v1"), ("k", "v2")),
        )
        after = p.Read(
            "issue",
            None,
            "sha256:aaa",
            None,
            current=True,
            complete=True,
            attributes=(("k", "v2"),),
        )
        self.assertEqual(
            p.source_changes((before,), (after,)), ("REPAIR_PENDING", "issue")
        )

    def test_validate_result_rejects_duplicate_captured_pointers_in_both_orders(
        self,
    ) -> None:
        scope = p.Ref("issue", "1")
        read_a = p.Read(
            "source-A", scope, "digest-a", 10.0, current=True, complete=True
        )
        read_b = p.Read(
            "source-A", scope, "digest-b", 20.0, current=True, complete=True
        )
        result = p.Result(
            "QUIESCENT", evidence=(p.Citation("source-A", "digest-b", 20.0),)
        )
        for reads in ((read_a, read_b), (read_b, read_a)):
            with self.subTest(reads=reads):
                evaluation = p.Evaluation(
                    scope=scope,
                    reads=reads,
                    targets=(scope,),
                    closed_targets=(scope,),
                    frontier_complete=True,
                    context_complete=True,
                )
                with self.assertRaisesRegex(p.ProgressError, "quiescence"):
                    p.validate_result(evaluation, result)

    def test_validate_result_rejects_blank_refresh_need_when_covered(self) -> None:
        scope = p.Ref("issue", "1")
        evaluation = p.Evaluation(
            scope=scope,
            reads=(
                p.Read(
                    "source-A", scope, "digest-a", 10.0, current=True, complete=True
                ),
            ),
            targets=(scope,),
            closed_targets=(),
            frontier_complete=True,
            context_complete=True,
        )
        for need in (("",), ("   ",)):
            with (
                self.subTest(need=need),
                self.assertRaisesRegex(p.ProgressError, "refresh"),
            ):
                p.validate_result(
                    evaluation,
                    p.Result("REFRESH", reason="need evidence", need=need),
                )

    def test_validate_result_rejects_quiescent_without_target_citation(self) -> None:
        scope = p.Ref("issue", "1")
        target = p.Ref("issue", "2")
        evaluation = p.Evaluation(
            scope=scope,
            reads=(
                p.Read(
                    "source-A", scope, "digest-a", 10.0, current=True, complete=True
                ),
                p.Read(
                    "source-B", target, "digest-b", 10.0, current=True, complete=True
                ),
            ),
            targets=(target,),
            closed_targets=(target,),
            frontier_complete=True,
            context_complete=True,
        )
        result = p.Result(
            "QUIESCENT", evidence=(p.Citation("source-A", "digest-a", 10.0),)
        )
        with self.assertRaisesRegex(p.ProgressError, "quiescence"):
            p.validate_result(evaluation, result)

    def test_validate_result_rejects_duplicate_waiting_gate_keys(self) -> None:
        scope = p.Ref("issue", "1")
        evaluation = p.Evaluation(
            scope=scope,
            reads=(),
            targets=(scope,),
            closed_targets=(),
            frontier_complete=True,
            context_complete=True,
            gates=(
                p.Gate("gate-1", "human:ktogias", waiting=True),
                p.Gate("gate-1", "human:ktogias", waiting=True),
            ),
        )
        result = p.Result(
            "WAITING",
            owner="human:ktogias",
            reason="awaiting review",
            resume_key="gate-1",
        )
        with self.assertRaisesRegex(p.ProgressError, "waiting"):
            p.validate_result(evaluation, result)

    def test_source_changes_rejects_duplicate_captured_pointers(self) -> None:
        scope = p.Ref("issue", "1")
        read_a = p.Read(
            "source-A", scope, "digest-a", 10.0, current=True, complete=True
        )
        read_a_dup = p.Read(
            "source-A", scope, "digest-a2", 11.0, current=True, complete=True
        )
        self.assertEqual(
            p.source_changes((read_a, read_a_dup), (read_a,)),
            ("SOURCE_PENDING", "source-A"),
        )

    def test_opening_does_not_rearm_closed_scope(self) -> None:
        self.assertEqual(p.opening("CLOSED", True), (False, False))
        self.assertEqual(p.opening("DISCHARGED", True), (False, True))
        self.assertEqual(p.opening(None, True), (True, False))

    def test_same_key_unchanged_newer_observation_advances_order_and_blocks_stale_rearm(
        self,
    ) -> None:
        s1 = p.Source("scope", "k1", "fp-A", "g1", True, ("acq", 1))
        s3 = p.Source("scope", "k1", "fp-A", "g1", True, ("acq", 3))
        s2 = p.Source("scope", "k1", "fp-B", "g1", True, ("acq", 2))
        merged, added, refresh = p.merge_sources((), (s1,))
        self.assertTrue(added)
        self.assertFalse(refresh)
        merged, added, refresh = p.merge_sources(merged, (s3,))
        self.assertFalse(added)
        self.assertFalse(refresh)
        self.assertEqual(merged[0].observed, ("acq", 3))
        merged, added, refresh = p.merge_sources(merged, (s2,))
        self.assertFalse(added)
        self.assertFalse(refresh)
        self.assertEqual(merged[0].fingerprint, "fp-A")
        self.assertEqual(merged[0].observed, ("acq", 3))

    def test_validate_refresh_rejects_blank_need_entries_under_both_coverage_states(
        self,
    ) -> None:
        scope = p.Ref("issue", "1")
        read = p.Read("source-A", scope, "digest-a", 10.0, current=True, complete=True)
        covered_eval = p.Evaluation(
            scope=scope,
            reads=(read,),
            targets=(scope,),
            closed_targets=(),
            frontier_complete=True,
            context_complete=True,
        )
        uncovered_eval = p.Evaluation(
            scope=scope,
            reads=(),
            targets=(scope,),
            closed_targets=(),
            frontier_complete=False,
            context_complete=True,
        )
        mixed = p.Result("REFRESH", reason="need more", need=("other", "   "))
        with self.assertRaisesRegex(p.ProgressError, "refresh"):
            p.validate_result(covered_eval, mixed)
        with self.assertRaisesRegex(p.ProgressError, "refresh"):
            p.validate_result(uncovered_eval, mixed)
        empty = p.Result("REFRESH", reason="need more", need=())
        with self.assertRaisesRegex(p.ProgressError, "refresh"):
            p.validate_result(covered_eval, empty)
        p.validate_result(uncovered_eval, empty)


if __name__ == "__main__":
    unittest.main()
