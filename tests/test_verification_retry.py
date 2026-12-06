"""Tests for bounded verification retry authorization."""

from __future__ import annotations

import unittest

from tools.verification_retry import RetryRequest, request_verification_retry


class VerificationRetryTests(unittest.TestCase):
    def _pr(self, head_sha: str = "a" * 40, state: str = "open") -> dict[str, object]:
        return {"number": 533, "state": state, "head": {"sha": head_sha}}

    def _run(
        self,
        *,
        head_sha: str = "a" * 40,
        path: str = ".github/workflows/verification.yml",
        status: str = "completed",
        conclusion: str = "failure",
        run_attempt: int = 1,
    ) -> dict[str, object]:
        return {
            "id": 47528612354,
            "path": path,
            "head_sha": head_sha,
            "status": status,
            "conclusion": conclusion,
            "run_attempt": run_attempt,
        }

    def test_executes_once_on_current_failed_run_and_reads_back(self) -> None:
        head = "a" * 40
        calls: list[int] = []
        run_reads = [
            self._run(
                head_sha=head, status="completed", conclusion="failure", run_attempt=1
            ),
            self._run(head_sha=head, status="queued", conclusion=None, run_attempt=2),  # type: ignore[arg-type]
        ]

        def rerun(run_id: int) -> None:
            calls.append(run_id)

        outcome = request_verification_retry(
            RetryRequest(pull_number=533, run_id=47528612354, head_sha=head),
            get_pull=lambda _n: self._pr(head_sha=head),
            get_run=lambda _r: run_reads.pop(0),
            rerun_failed_jobs=rerun,
        )
        self.assertTrue(outcome.executed)
        self.assertEqual(outcome.reason, "retried")
        self.assertEqual(outcome.status, "queued")
        self.assertEqual(outcome.run_attempt, 2)
        self.assertEqual(calls, [47528612354])

    def test_stale_head_has_no_effect(self) -> None:
        calls: list[int] = []
        outcome = request_verification_retry(
            RetryRequest(pull_number=533, run_id=47528612354, head_sha="a" * 40),
            get_pull=lambda _n: self._pr(head_sha="b" * 40),
            get_run=lambda _r: self._run(head_sha="a" * 40),
            rerun_failed_jobs=lambda r: calls.append(r),
        )
        self.assertFalse(outcome.executed)
        self.assertEqual(outcome.reason, "stale-head")
        self.assertEqual(calls, [])

    def test_duplicate_in_progress_run_has_no_effect(self) -> None:
        head = "a" * 40
        calls: list[int] = []
        outcome = request_verification_retry(
            RetryRequest(pull_number=533, run_id=47528612354, head_sha=head),
            get_pull=lambda _n: self._pr(head_sha=head),
            get_run=lambda _r: self._run(head_sha=head, status="in_progress"),
            rerun_failed_jobs=lambda r: calls.append(r),
        )
        self.assertFalse(outcome.executed)
        self.assertEqual(outcome.reason, "run-in-progress")
        self.assertEqual(calls, [])

    def test_untrusted_workflow_has_no_effect(self) -> None:
        head = "a" * 40
        calls: list[int] = []
        outcome = request_verification_retry(
            RetryRequest(pull_number=533, run_id=47528612354, head_sha=head),
            get_pull=lambda _n: self._pr(head_sha=head),
            get_run=lambda _r: self._run(
                head_sha=head, path=".github/workflows/other.yml"
            ),
            rerun_failed_jobs=lambda r: calls.append(r),
        )
        self.assertFalse(outcome.executed)
        self.assertEqual(outcome.reason, "wrong-workflow")
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
