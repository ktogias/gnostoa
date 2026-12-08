"""Single Python owner for isolated Git execution (#368)."""

from __future__ import annotations

import os
import signal
import subprocess  # nosec B404 -- spawns trusted git executable with isolated_git_env and bounded_process.drain
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from tools import bounded_process
from tools.trusted_path import TRUSTED_PATH, trusted_executable

_PROTECTED_ENV_KEYS = frozenset(
    {
        "PATH",
        "LC_ALL",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_NOSYSTEM",
        "GIT_ATTR_NOSYSTEM",
        "GIT_NO_REPLACE_OBJECTS",
        "GIT_TERMINAL_PROMPT",
        "GIT_OPTIONAL_LOCKS",
        "GIT_ALLOW_PROTOCOL",
        "GIT_NO_LAZY_FETCH",
        "GIT_CONFIG_PARAMETERS",
        "GIT_DIR",
        "GIT_EXEC_PATH",
        "GIT_SSH_COMMAND",
        "GIT_PROXY_COMMAND",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_VALUE_0",
        "GIT_CONFIG_KEY_1",
        "GIT_CONFIG_VALUE_1",
        "GIT_CONFIG_KEY_2",
        "GIT_CONFIG_VALUE_2",
    }
)

_ALLOWED_EXTRA_ENV_KEYS = frozenset(
    {
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_AUTHOR_DATE",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
        "GIT_COMMITTER_DATE",
    }
)

_DEFAULT_TIMEOUT_SECONDS = 60.0
_DEFAULT_OUTPUT_CAP_BYTES = 10 * 1024 * 1024


def git_executable() -> str:
    """Return the absolute path to git on TRUSTED_PATH."""
    return trusted_executable("git")


def isolated_git_env(
    base_env: Mapping[str, str] | None = None,
    *,
    extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build an isolated Git environment from an explicit allowlist, free of caller overrides.

    ``base_env`` is accepted for caller compatibility and intentionally ignored.
    Scope boundary: disables caller, global, and system config/attributes plus
    ``core.hooksPath``, ``core.fsmonitor``, and ``core.attributesFile``;
    repository-local ``.git/config`` (e.g. ``filter.<name>.smudge``) and
    ``.gitattributes`` remain active for the target repository.
    """
    _ = base_env
    env: dict[str, str] = {
        "PATH": TRUSTED_PATH,
        "LC_ALL": "C",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_CONFIG_COUNT": "3",
        "GIT_CONFIG_KEY_0": "core.hooksPath",
        "GIT_CONFIG_VALUE_0": os.devnull,
        "GIT_CONFIG_KEY_1": "core.fsmonitor",
        "GIT_CONFIG_VALUE_1": "false",
        "GIT_CONFIG_KEY_2": "core.attributesFile",
        "GIT_CONFIG_VALUE_2": os.devnull,
    }
    if extra:
        for key, value in extra.items():
            if key in _PROTECTED_ENV_KEYS or key not in _ALLOWED_EXTRA_ENV_KEYS:
                raise ValueError(
                    f"cannot override non-allowlisted isolated Git env key: {key}"
                )
            env[key] = value
    return env


def _drain_git_process(
    process: subprocess.Popen[bytes],
    *,
    timeout: float,
    cap: int,
) -> tuple[bounded_process.Drained, bytes, bytes]:
    """Drain stdout/stderr from a git subprocess and ensure it is reaped and closed."""
    chunks: dict[str, list[bytes]] = {"stdout": [], "stderr": []}
    streams = {}
    if process.stdout is not None:
        streams["stdout"] = process.stdout
    if process.stderr is not None:
        streams["stderr"] = process.stderr

    def _sink(name: str, data: bytes) -> None:
        chunks[name].append(data)

    try:
        drained = bounded_process.drain(
            process,
            streams,
            _sink,
            deadline=time.monotonic() + timeout,
            cap=cap,
        )
    finally:
        if hasattr(os, "killpg") and isinstance(process.pid, int) and process.pid > 0:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass
        reap_error = bounded_process.reap(process, timeout=5)
        if process.stdout is not None:
            process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()

    if reap_error is not None and drained.outcome == "exited":
        raise RuntimeError(
            f"failed to reap isolated git process: {reap_error}"
        ) from reap_error

    return drained, b"".join(chunks["stdout"]), b"".join(chunks["stderr"])


def run_isolated_git(
    args: Sequence[str],
    *,
    cwd: Path | str | None = None,
    extra_env: Mapping[str, str] | None = None,
    check: bool = True,
    text: bool = True,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    cap: int = _DEFAULT_OUTPUT_CAP_BYTES,
) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
    """Execute git from TRUSTED_PATH with an isolated Git environment and bounded drain."""
    cmd = [git_executable(), *args]
    process = subprocess.Popen(  # nosec B603  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit -- cmd[0] is resolved via TRUSTED_PATH; env is isolated_git_env
        cmd,
        cwd=cwd,
        env=isolated_git_env(extra=extra_env),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    drained, stdout_bytes, stderr_bytes = _drain_git_process(
        process, timeout=timeout, cap=cap
    )
    stdout: str | bytes = (
        stdout_bytes.decode("utf-8", errors="replace") if text else stdout_bytes
    )
    stderr: str | bytes = (
        stderr_bytes.decode("utf-8", errors="replace") if text else stderr_bytes
    )

    if drained.outcome != "exited":
        if drained.outcome == "deadline":
            raise subprocess.TimeoutExpired(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit -- an exception value, no process is started
                cmd, timeout, output=stdout, stderr=stderr
            )
        raise RuntimeError(f"isolated git execution failed: {drained.outcome}")

    returncode = drained.returncode if drained.returncode is not None else 1
    if check and returncode != 0:
        raise subprocess.CalledProcessError(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit -- an exception value, no process is started
            returncode, cmd, output=stdout, stderr=stderr
        )
    return subprocess.CompletedProcess(  # type: ignore[return-value]  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit.dangerous-subprocess-use-audit -- a result value, no process is started
        cmd, returncode, stdout=stdout, stderr=stderr
    )
