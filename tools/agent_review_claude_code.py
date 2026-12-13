"""The Claude Code agent adapter for the agent review pipeline (Decision 0100).

Translates what the pinned Claude Code action leaves behind -- its execution file, a
JSON list of turns -- into the core's ``AgentReport``, and declares what only this
agent knows: its display name, its mention token and the shape of its own keys. Every
other step is the neutral core's.

Success must be stated, never inferred from the absence of a failure signal. The
native envelope carries `subtype: "success"` with `is_error: false` on a run that
finished. This repository established that in
`knowledge/assessments/native-structured-review-handoff.md`, whose declared
`claude-structured` adapter requires exactly that pair, and which retains a mutant
(`M1-ignore-success-subtype-isolated`) showing that ignoring the success subtype
produces three assertion failures against its oracle.
"""

from __future__ import annotations

import json
import math
import pathlib
import re
from typing import Any

from tools.agent_review_delivery import SecretPattern
from tools.agent_review_report import (
    AgentReport,
    ExecutionBudget,
    ExecutionResult,
    ExecutionUsage,
    evaluate_execution,
    unavailable,
)

REVIEWER_NAME = "Claude"
# What a request must carry to be one for this agent. Matched case-insensitively, as
# the provider's own trigger filter matches it.
MENTION = "@claude"
# The agent's Read tool truncates a physical line beyond roughly this length and
# offsets into a file by line, so every reader-facing artefact wraps longer lines.
READ_LINE_CAP = 1900
# The execution file holds every turn, not just the report, so its bound is larger.
MAX_EXECUTION_BYTES = 8 * 1024 * 1024
SECRET_PATTERNS: tuple[SecretPattern, ...] = (
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic key"),
)


def _terminal_result(turns: list[Any]) -> dict[str, Any] | None:
    """Return the single result envelope if it ends ``turns``, else ``None``."""
    results = [t for t in turns if isinstance(t, dict) and t.get("type") == "result"]
    if len(results) != 1 or turns[-1] is not results[0]:
        return None
    return dict(results[0])


def run_succeeded(turns: list[Any]) -> bool:
    """Return whether the execution stream ends in a successful result envelope.

    The heading a summary publishes is a claim about the run, not only about the text.
    A reviewer that hits the turn limit or errors after emitting text still produces a
    result turn -- carrying ``is_error: true`` or a non-success subtype, and often a
    diagnostic string where the report would be. So an envelope without a subtype is
    *unknown*, not successful: it says no more than no envelope does.
    """
    # Exactly one envelope, as this repository's native adapter requires ("No unique
    # successful Claude result"). With two, the status came from one and the text
    # could come from another, so an error diagnostic followed by an empty success
    # was published as a finished review.
    only = _terminal_result(turns)
    if only is None:
        return False
    # `is False`, not falsiness: a missing, null or zero flag is the absence of a
    # failure signal, which is exactly what the rule above refuses.
    return only.get("is_error") is False and only.get("subtype") == "success"


def _last_assistant_text(turns: list[Any]) -> str:
    """Return the last non-empty assistant text block, or empty string."""
    for turn in reversed(turns):
        texts = _assistant_texts(turn)
        if texts:
            return "\n".join(texts)
    return ""


def _all_assistant_text(turns: list[Any]) -> str:
    """Return all non-empty assistant text blocks in order, or empty string."""
    parts: list[str] = []
    for turn in turns:
        texts = _assistant_texts(turn)
        if texts:
            parts.append("\n".join(texts))
    return "\n\n".join(parts)


def final_report(turns: list[Any]) -> tuple[str, bool]:
    """Return the reviewer's final text, and whether the run that produced it finished.

    The two travel together because the caller cannot recover the second from the
    first: a diagnostic and a report are both non-empty strings.
    """
    execution = extract_execution(turns)
    if execution.provider_complete:
        return execution.report_text, True
    if execution.diagnostic and execution.partial_text:
        return f"{execution.diagnostic}\n\n{execution.partial_text}", False
    if execution.diagnostic:
        return execution.diagnostic, False
    if execution.partial_text:
        return execution.partial_text, False
    return "", False


def _result_text(turn: Any) -> str:
    """The non-blank result string of a result turn, or "" for anything else.

    A result turn carrying an empty string is not a report. Returning it shadowed real
    assistant text and published "the reviewer produced no final text".
    """
    if not isinstance(turn, dict) or turn.get("type") != "result":
        return ""
    result = turn.get("result")
    return result if isinstance(result, str) and result.strip() else ""


def _assistant_texts(turn: Any) -> list[str]:
    """The text blocks of an assistant turn, and nothing from any other turn."""
    if not isinstance(turn, dict) or turn.get("type") != "assistant":
        return []
    message = turn.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    return [
        block["text"]
        for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]


def _extract_usage(only: dict[str, Any]) -> tuple[ExecutionUsage | None, bool]:
    raw_turns = only.get("num_turns")
    num_turns = (
        raw_turns
        if isinstance(raw_turns, int) and not isinstance(raw_turns, bool)
        else None
    )
    raw_cost = only.get("total_cost_usd")
    cost_usd: float | None = None
    if isinstance(raw_cost, (int, float)) and not isinstance(raw_cost, bool):
        try:
            candidate_cost = float(raw_cost)
        except OverflowError:
            candidate_cost = None
        if candidate_cost is not None and math.isfinite(candidate_cost):
            cost_usd = candidate_cost
    raw_subtype = only.get("subtype")
    subtype = raw_subtype if isinstance(raw_subtype, str) and raw_subtype else None
    budget_exhausted = subtype == "error_max_turns"
    if num_turns is None and cost_usd is None and subtype is None:
        return None, budget_exhausted
    return (
        ExecutionUsage(
            turns=num_turns,
            cost_usd=cost_usd,
            provider_status=subtype,
        ),
        budget_exhausted,
    )


def extract_execution(turns: list[Any]) -> ExecutionResult:
    """Translate Claude execution turns into a neutral ``ExecutionResult``."""
    only = _terminal_result(turns)
    usage: ExecutionUsage | None = None
    budget_exhausted = False
    if only is not None:
        usage, budget_exhausted = _extract_usage(only)

    complete = run_succeeded(turns)
    result = _result_text(only) if only is not None else ""
    assistant = _last_assistant_text(turns)
    partial_text = _all_assistant_text(turns)
    if complete:
        return ExecutionResult(
            provider_complete=True,
            report_text=result or assistant,
            partial_text=partial_text,
            usage=usage,
            budget_exhausted=budget_exhausted,
        )
    return ExecutionResult(
        provider_complete=False,
        report_text="",
        partial_text=partial_text,
        diagnostic=result,
        usage=usage,
        budget_exhausted=budget_exhausted,
    )


def _build_report(
    turns: list[object],
    *,
    configured_turns: int | None,
    config_error: str | None = None,
) -> AgentReport:
    """Build an AgentReport from parsed execution turns."""
    budget = (
        ExecutionBudget(max_turns=configured_turns)
        if configured_turns is not None
        else None
    )
    return evaluate_execution(
        extract_execution(turns), budget, config_error=config_error
    )


def read_report(
    execution_file: pathlib.Path,
    *,
    configured_turns: int | None = None,
    config_error: str | None = None,
) -> AgentReport:
    """Return the report the execution file holds, or an unavailable one saying why."""
    try:
        # Checked before the parse. The report is bounded later, but the whole
        # execution file is materialised first, so an oversized one would consume
        # runner memory before any bound applied -- a bound that arrives after the cost
        # is not a bound.
        size = execution_file.stat().st_size
        if size > MAX_EXECUTION_BYTES:
            return unavailable(
                f"The execution output is too large to publish safely "
                f"({size} bytes, limit {MAX_EXECUTION_BYTES}). The job's logs hold it."
            )
        turns = json.loads(execution_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return unavailable(f"Could not read the execution output: {error}")
    if not isinstance(turns, list):
        return unavailable("The execution output was not a list of turns.")
    return _build_report(
        turns, configured_turns=configured_turns, config_error=config_error
    )
