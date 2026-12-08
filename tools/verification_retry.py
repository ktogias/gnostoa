"""Authorize and confirm a bounded retry for an exact failed verification run."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

REGISTERED_VERIFICATION_WORKFLOW = ".github/workflows/verification.yml"
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")


@dataclass(frozen=True)
class RetryRequest:
    """Bounded verification retry request for a pull request head."""

    pull_number: int
    run_id: int
    head_sha: str
    nonce: str = ""


@dataclass(frozen=True)
class RetryOutcome:
    """Result of validating and optionally executing a verification retry."""

    executed: bool
    reason: str
    run_id: int
    head_sha: str
    status: str | None = None
    run_attempt: int | None = None


def request_verification_retry(
    request: RetryRequest,
    *,
    get_pull: Callable[[int], dict[str, Any]],
    get_run: Callable[[int], dict[str, Any]],
    rerun_failed_jobs: Callable[[int], Any],
) -> RetryOutcome:
    """Validate ``request`` against live PR and run state, then rerun once if eligible."""
    if (
        request.pull_number <= 0
        or request.run_id <= 0
        or not _SHA_RE.match(request.head_sha)
    ):
        return RetryOutcome(
            executed=False,
            reason="invalid-request",
            run_id=request.run_id,
            head_sha=request.head_sha,
        )

    pr = get_pull(request.pull_number)
    if pr.get("state") != "open":
        return RetryOutcome(
            executed=False,
            reason="pull-not-open",
            run_id=request.run_id,
            head_sha=request.head_sha,
        )

    pr_head = pr.get("head")
    pr_head_sha = pr_head.get("sha") if isinstance(pr_head, dict) else None
    if pr_head_sha != request.head_sha:
        return RetryOutcome(
            executed=False,
            reason="stale-head",
            run_id=request.run_id,
            head_sha=request.head_sha,
        )

    run = get_run(request.run_id)
    if run.get("path") != REGISTERED_VERIFICATION_WORKFLOW:
        return RetryOutcome(
            executed=False,
            reason="wrong-workflow",
            run_id=request.run_id,
            head_sha=request.head_sha,
        )

    if run.get("head_sha") != request.head_sha:
        return RetryOutcome(
            executed=False,
            reason="stale-run-head",
            run_id=request.run_id,
            head_sha=request.head_sha,
        )

    status = run.get("status")
    if status != "completed":
        return RetryOutcome(
            executed=False,
            reason="run-in-progress",
            run_id=request.run_id,
            head_sha=request.head_sha,
            status=status if isinstance(status, str) else None,
        )

    if run.get("conclusion") != "failure":
        return RetryOutcome(
            executed=False,
            reason="run-not-failed",
            run_id=request.run_id,
            head_sha=request.head_sha,
            status=status,
        )

    rerun_failed_jobs(request.run_id)
    updated = get_run(request.run_id)
    updated_status = updated.get("status")
    updated_attempt = updated.get("run_attempt")
    return RetryOutcome(
        executed=True,
        reason="retried",
        run_id=request.run_id,
        head_sha=request.head_sha,
        status=updated_status if isinstance(updated_status, str) else None,
        run_attempt=updated_attempt if isinstance(updated_attempt, int) else None,
    )


def _github_request(
    method: str,
    url: str,
    token: str,
) -> dict[str, Any]:
    if not url.startswith("https://"):
        raise ValueError(f"Unsupported URL scheme: {url}")
    req = urllib.request.Request(
        url,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # nosec B310 -- scheme is restricted to https://
        body = resp.read().decode("utf-8")
    return json.loads(body) if body.strip() else {}


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for bounded verification retry."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pull-number", type=int, required=True)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--head-sha", required=True)
    parser.add_argument("--nonce", default="")
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        print("GITHUB_TOKEN is required", file=sys.stderr)
        return 2

    api_base = f"https://api.github.com/repos/{args.repo}"
    outcome = request_verification_retry(
        RetryRequest(
            pull_number=args.pull_number,
            run_id=args.run_id,
            head_sha=args.head_sha,
            nonce=args.nonce,
        ),
        get_pull=lambda n: _github_request("GET", f"{api_base}/pulls/{n}", token),
        get_run=lambda r: _github_request("GET", f"{api_base}/actions/runs/{r}", token),
        rerun_failed_jobs=lambda r: _github_request(
            "POST", f"{api_base}/actions/runs/{r}/rerun-failed-jobs", token
        ),
    )
    print(json.dumps(asdict(outcome), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
