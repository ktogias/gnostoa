"""Publish the reviewer's report: the GitHub Actions composition (Decision 0100).

The rules are the neutral core's (`tools/agent_review_report.py`: a literal-text
summary, a bounded handoff written status-last) and the Claude Code adapter's
(`tools/agent_review_claude_code.py`: what the execution file says). This file only
wires them to what GitHub Actions supplies: the execution file, the step summary and
the handoff directory under the runner's temporary area.

The pinned action's own `display_report` input warns that it "outputs Claude-authored
content in the GitHub Step Summary" and "should only be used in cases where the action
is used solely with trusted input" -- and this job's input is a candidate Pull Request,
which is untrusted by definition. So the action's rendering is disabled and the report
is published here instead (Decision 0094 rule 22).

Invoked from `.github/workflows/claude.yml`, which runs from the repository's default
branch, so this file is not candidate-supplied.
"""

from __future__ import annotations

import os
import pathlib
import re
import sys

from tools import agent_review_claude_code as claude
from tools import agent_review_github as github
from tools.agent_review_paths import within
from tools.agent_review_report import (
    AgentReport,
    ExecutionBudget,
    evaluate_execution,
    for_handoff,
    render_summary,
    unavailable,
)
from tools.agent_review_report import write_handoff as write_report

_NO_EXECUTION = (
    "The reviewer produced no execution output: it failed before writing\n"
    "one, so there is nothing to publish. The job's logs hold the reason."
)
_SECRETS = github.SECRET_PATTERNS + claude.SECRET_PATTERNS
_INT_PATTERN = re.compile(r"\A[+-]?[0-9]+\Z")


def resolve_budget(
    raw_max_turns: str | None = None,
) -> tuple[ExecutionBudget | None, str | None]:
    """Resolve ``--max-turns`` or ``MAX_TURNS`` into an ``ExecutionBudget`` or error."""
    raw = os.environ.get("MAX_TURNS") if raw_max_turns is None else raw_max_turns
    if raw is None:
        return None, None
    stripped = raw.strip()
    if not _INT_PATTERN.match(stripped):
        return (
            None,
            f"Invalid --max-turns configuration: {raw!r} must be a positive integer.",
        )
    value = int(stripped)
    if value <= 0:
        return (
            ExecutionBudget(max_turns=value),
            "ExecutionBudget.max_turns must be a positive integer.",
        )
    return ExecutionBudget(max_turns=value), None


def _build_report(
    execution_file: pathlib.Path,
    *,
    budget: ExecutionBudget | None = None,
    config_error: str | None = None,
) -> AgentReport:
    extracted = claude.read_execution(execution_file)
    if isinstance(extracted, AgentReport):
        return extracted
    return evaluate_execution(extracted, budget, config_error=config_error)


def render(
    execution_file: pathlib.Path,
    *,
    budget: ExecutionBudget | None = None,
    config_error: str | None = None,
) -> str:
    """Return the publishable summary for ``execution_file``."""
    return render_summary(
        _build_report(execution_file, budget=budget, config_error=config_error),
        reviewer=claude.REVIEWER_NAME,
        secret_patterns=_SECRETS,
    )


def handoff(
    execution_file: pathlib.Path,
    *,
    budget: ExecutionBudget | None = None,
    config_error: str | None = None,
) -> tuple[str, str, bool]:
    """Return the status, text and cut the posting job will receive."""
    bounded = for_handoff(
        _build_report(execution_file, budget=budget, config_error=config_error)
    )
    return bounded.status, bounded.text, bounded.cut


def write_handoff(
    execution_file: pathlib.Path,
    directory: pathlib.Path,
    *,
    budget: ExecutionBudget | None = None,
    config_error: str | None = None,
) -> None:
    """Hand the report in ``execution_file`` over through ``directory``."""
    write_report(
        _build_report(execution_file, budget=budget, config_error=config_error),
        directory,
        secret_patterns=_SECRETS,
    )


def _parse_argv(argv: list[str]) -> tuple[str | None, list[str]] | None:
    raw_max_turns: str | None = None
    positional: list[str] = []
    index = 1
    while index < len(argv):
        arg = argv[index]
        if arg == "--max-turns":
            if index + 1 >= len(argv):
                return None
            raw_max_turns = argv[index + 1]
            index += 2
        elif arg.startswith("--max-turns="):
            raw_max_turns = arg.split("=", 1)[1]
            index += 1
        elif arg.startswith("--"):
            return None
        else:
            positional.append(arg)
            index += 1
    if len(positional) not in (2, 3):
        return None
    return raw_max_turns, positional


def main(argv: list[str]) -> int:
    """Publish the reviewer's report from the execution file named by ``argv``.

    A third positional argument names a directory to hand the report to the posting job in.
    """
    parsed = _parse_argv(argv)
    if parsed is None:
        print(
            f"usage: {argv[0]} [--max-turns N] <execution-file> <summary-file> [<handoff-directory>]",
            file=sys.stderr,
        )
        return 2
    raw_max_turns, positional = parsed
    budget, config_error = resolve_budget(raw_max_turns)
    # The step no longer gates on the action having produced an execution file, so this
    # has to handle its absence. Confining a path that does not exist, or refusing an
    # empty one, would crash here and publish nothing -- the same silent failure the
    # gate removal was meant to end, one layer down. The adapter already reports an
    # unreadable file, so the path is confined without requiring it to exist.
    raw = positional[0]
    if not raw.strip():
        summary_only = within(positional[1], "", must_exist=False)
        with summary_only.open("a", encoding="utf-8") as handle:
            # The heading every other unavailable case uses. "Claude review report"
            # is reserved for a finished review, and a reader scans headings.
            handle.write(
                render_summary(
                    unavailable(_NO_EXECUTION),
                    reviewer=claude.REVIEWER_NAME,
                    secret_patterns=_SECRETS,
                )
            )
        return 0
    execution = within(raw, "RUNNER_TEMP", must_exist=False)
    report = _build_report(execution, budget=budget, config_error=config_error)
    # The summary path is not held to a root. GITHUB_STEP_SUMMARY happens to live under
    # RUNNER_TEMP on today's hosted runners, but that is an implementation detail, and
    # refusing the report because the runner moved a file would lose the review over an
    # assumption about its layout. It is still resolved, required to be absolute with an
    # existing parent, and refused if it traverses.
    summary = within(positional[1], "", must_exist=False)
    with summary.open("a", encoding="utf-8") as handle:
        handle.write(
            render_summary(
                report,
                reviewer=claude.REVIEWER_NAME,
                secret_patterns=_SECRETS,
            )
        )
    if len(positional) == 3:
        # After the summary, so a handoff that cannot be made never costs the review its
        # first destination. The posting job then reports the review as unavailable.
        try:
            if os.path.lexists(positional[2]):
                raise ValueError(
                    f"the handoff directory {positional[2]} already exists"
                )
            write_report(
                report,
                within(positional[2], "RUNNER_TEMP", must_exist=False),
                secret_patterns=_SECRETS,
            )
        except (OSError, ValueError) as error:
            print(f"ERROR: could not hand the report over: {error}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
