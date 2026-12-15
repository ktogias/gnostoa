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

from tools.agent_review_report import (
    AgentReport,
    ExecutionBudget,
    ExecutionResult,
    ExecutionUsage,
    SecretPattern,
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


def _terminal_result_turn(turns: list[Any]) -> dict[str, Any] | None:
    """Return the unique result envelope if and only if it terminates ``turns``."""
    results = [t for t in turns if isinstance(t, dict) and t.get("type") == "result"]
    if len(results) != 1:
        return None
    (only,) = results
    if turns[-1] is not only or not isinstance(only, dict):
        return None
    return only


def run_succeeded(turns: list[Any]) -> bool:
    """Return whether the execution stream ends in a successful result envelope.

    The heading a summary publishes is a claim about the run, not only about the text.
    A reviewer that hits the turn limit or errors after emitting text still produces a
    result turn -- carrying ``is_error: true`` or a non-success subtype, and often a
    diagnostic string where the report would be. So an envelope without a subtype is
    *unknown*, not successful: it says no more than no envelope does.
    """
    only = _terminal_result_turn(turns)
    if only is None:
        return False
    # `is False`, not falsiness: a missing, null or zero flag is the absence of a
    # failure signal, which is exactly what the rule above refuses.
    return only.get("is_error") is False and only.get("subtype") == "success"


_INVALID_COST_DIAGNOSTIC = "Execution output had invalid cost_usd."


def _parse_cost_usd(only: dict[str, Any]) -> tuple[float | None, str | None]:
    raw_cost = only.get("total_cost_usd")
    if raw_cost is None:
        raw_cost = only.get("cost_usd")
    if raw_cost is None:
        return None, None
    if not isinstance(raw_cost, (int, float)) or isinstance(raw_cost, bool):
        return None, _INVALID_COST_DIAGNOSTIC
    try:
        parsed_cost = float(raw_cost)
    except OverflowError:
        return None, _INVALID_COST_DIAGNOSTIC
    if math.isfinite(parsed_cost) and parsed_cost >= 0:
        return parsed_cost, None
    return None, _INVALID_COST_DIAGNOSTIC


def _extract_usage(
    only: dict[str, Any] | None,
) -> tuple[ExecutionUsage | None, str]:
    if only is None:
        return None, ""
    raw_subtype = only.get("subtype")
    provider_status = raw_subtype if isinstance(raw_subtype, str) else None
    diag_parts: list[str] = []

    raw_turns = only.get("num_turns")
    turns: int | None = None
    if raw_turns is not None:
        if isinstance(raw_turns, int):
            turns = raw_turns
        else:
            diag_parts.append("Execution output had invalid num_turns.")

    cost_usd, cost_diag = _parse_cost_usd(only)
    if cost_diag is not None:
        diag_parts.append(cost_diag)

    if turns is None and cost_usd is None and provider_status is None:
        return None, "; ".join(diag_parts)
    return (
        ExecutionUsage(
            turns=turns,
            cost_usd=cost_usd,
            provider_status=provider_status,
        ),
        "; ".join(diag_parts),
    )


def _collect_assistant_messages(turns: list[Any]) -> list[str]:
    messages: list[str] = []
    for turn in turns:
        texts = _assistant_texts(turn)
        if texts:
            message = "\n".join(texts)
            if message.strip():
                messages.append(message)
    return messages


def _incomplete_result_text(turns: list[Any], only: dict[str, Any] | None) -> str:
    if only is not None:
        return _result_text(only)
    for turn in reversed(turns):
        result_text = _result_text(turn)
        if result_text:
            return result_text
    return ""


def extract_execution(turns: list[Any]) -> ExecutionResult:
    """Translate Claude turn records into the core's normalized ``ExecutionResult``."""
    assistant_messages = _collect_assistant_messages(turns)
    all_assistant_text = "\n\n".join(assistant_messages)
    earlier_assistant_text = "\n\n".join(assistant_messages[:-1])
    last_assistant_text = assistant_messages[-1] if assistant_messages else ""

    only = _terminal_result_turn(turns)
    provider_complete = (
        only is not None
        and only.get("is_error") is False
        and only.get("subtype") == "success"
    )
    usage, usage_diag = _extract_usage(only)
    subtype = usage.provider_status if usage is not None else None
    budget_exhausted = subtype == "error_max_turns"

    if provider_complete and only is not None:
        result_text = _result_text(only)
        report_text = result_text or last_assistant_text
        partial_text = all_assistant_text if result_text else earlier_assistant_text
        diagnostic = usage_diag
    else:
        result_text = _incomplete_result_text(turns, only)
        diag_pieces = [piece for piece in (result_text, usage_diag) if piece]
        diagnostic = "\n".join(diag_pieces)
        partial_text = all_assistant_text
        report_text = ""

    return ExecutionResult(
        provider_complete=provider_complete,
        report_text=report_text,
        partial_text=partial_text,
        diagnostic=diagnostic,
        usage=usage,
        budget_exhausted=budget_exhausted,
    )


def final_report(
    turns: list[Any],
    budget: ExecutionBudget | None = None,
    *,
    config_error: str | None = None,
) -> tuple[str, bool]:
    """Return the reviewer's final text, and whether the run that produced it finished.

    Delegates to ``extract_execution`` and ``evaluate_execution`` so there is a single
    extraction authority.
    """
    report = evaluate_execution(
        extract_execution(turns),
        budget,
        config_error=config_error,
    )
    return report.text, report.status == "complete"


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


def read_execution(execution_file: pathlib.Path) -> ExecutionResult | AgentReport:
    """Read ``execution_file`` into a normalized ``ExecutionResult`` or unavailable report."""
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
    except (OSError, ValueError, RecursionError) as error:
        return unavailable(f"Could not read the execution output: {error}")
    if not isinstance(turns, list):
        return unavailable("The execution output was not a list of turns.")
    return extract_execution(turns)


def read_report(
    execution_file: pathlib.Path,
    budget: ExecutionBudget | None = None,
    *,
    config_error: str | None = None,
) -> AgentReport:
    """Return the report the execution file holds, evaluated against ``budget``."""
    extracted = read_execution(execution_file)
    if isinstance(extracted, AgentReport):
        return extracted
    return evaluate_execution(extracted, budget, config_error=config_error)
