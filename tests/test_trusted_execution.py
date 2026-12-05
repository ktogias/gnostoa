"""Tests for tools.trusted_execution: the single Python owner for isolated Git execution."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from tools.trusted_path import TRUSTED_PATH


class IsolatedGitEnvTests(unittest.TestCase):
    def test_isolated_git_env_strips_caller_git_overrides_and_sets_trusted_path(
        self,
    ) -> None:
        from tools.trusted_execution import isolated_git_env

        tmp_root = Path(tempfile.gettempdir())
        dirty_env = {
            "PATH": f"{tmp_root / 'evil'}:/usr/bin",
            "HOME": "/home/test",
            "GIT_EXEC_PATH": str(tmp_root / "evil-git-exec"),
            "GIT_DIR": str(tmp_root / "evil-git-dir"),
            "GIT_WORK_TREE": str(tmp_root / "evil-worktree"),
            "GIT_CONFIG_PARAMETERS": "'core.fsmonitor=evil'",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.sshCommand",
            "GIT_CONFIG_VALUE_0": "evil",
            "GIT_REPLACE_REF_BASE": "refs/evil/",
        }

        clean = isolated_git_env(dirty_env)

        self.assertEqual(clean["PATH"], TRUSTED_PATH)
        self.assertEqual(clean["LC_ALL"], "C")
        self.assertNotIn("HOME", clean)
        self.assertNotIn("GIT_EXEC_PATH", clean)
        self.assertNotIn("GIT_DIR", clean)
        self.assertNotIn("GIT_WORK_TREE", clean)
        self.assertNotIn("GIT_CONFIG_PARAMETERS", clean)
        self.assertNotIn("GIT_REPLACE_REF_BASE", clean)
        self.assertEqual(clean["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(clean["GIT_CONFIG_SYSTEM"], os.devnull)
        self.assertEqual(clean["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(clean["GIT_ATTR_NOSYSTEM"], "1")
        self.assertEqual(clean["GIT_NO_REPLACE_OBJECTS"], "1")
        self.assertEqual(clean["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(clean["GIT_OPTIONAL_LOCKS"], "0")
        self.assertEqual(clean["GIT_ALLOW_PROTOCOL"], "")
        self.assertEqual(clean["GIT_NO_LAZY_FETCH"], "1")
        self.assertEqual(clean["GIT_CONFIG_COUNT"], "3")
        self.assertEqual(clean["GIT_CONFIG_KEY_0"], "core.hooksPath")
        self.assertEqual(clean["GIT_CONFIG_VALUE_0"], os.devnull)
        self.assertEqual(clean["GIT_CONFIG_KEY_1"], "core.fsmonitor")
        self.assertEqual(clean["GIT_CONFIG_VALUE_1"], "false")
        self.assertEqual(clean["GIT_CONFIG_KEY_2"], "core.attributesFile")
        self.assertEqual(clean["GIT_CONFIG_VALUE_2"], os.devnull)

    def test_isolated_git_env_rejects_protected_extra_overrides(self) -> None:
        from tools.trusted_execution import isolated_git_env

        for protected_key in (
            "PATH",
            "LC_ALL",
            "GIT_DIR",
            "GIT_SSH_COMMAND",
            "GIT_PROXY_COMMAND",
            "GIT_ALLOW_PROTOCOL",
            "GIT_TERMINAL_PROMPT",
            "GIT_CONFIG_GLOBAL",
            "GIT_CONFIG_PARAMETERS",
            "GIT_NO_LAZY_FETCH",
            "GIT_CONFIG_COUNT",
            "GIT_CONFIG_KEY_0",
            "GIT_CONFIG_VALUE_0",
            "GIT_CONFIG_KEY_1",
            "GIT_CONFIG_VALUE_1",
            "GIT_CONFIG_KEY_2",
            "GIT_CONFIG_VALUE_2",
        ):
            with self.subTest(key=protected_key), self.assertRaises(ValueError):
                isolated_git_env(extra={protected_key: "override"})

    def test_protected_env_keys_includes_ssh_and_proxy_commands(self) -> None:
        from tools.trusted_execution import _PROTECTED_ENV_KEYS

        self.assertIn("GIT_SSH_COMMAND", _PROTECTED_ENV_KEYS)
        self.assertIn("GIT_PROXY_COMMAND", _PROTECTED_ENV_KEYS)

    def test_isolated_git_env_applies_extra_overrides(self) -> None:
        from tools.trusted_execution import isolated_git_env

        tmp_root = Path(tempfile.gettempdir())
        evil_path = str(tmp_root / "evil")
        clean = isolated_git_env({"PATH": evil_path}, extra={"GIT_AUTHOR_NAME": "Test"})
        self.assertEqual(clean["GIT_AUTHOR_NAME"], "Test")
        self.assertEqual(clean["PATH"], TRUSTED_PATH)

    def test_run_isolated_git_executes_git_version(self) -> None:
        from unittest import mock

        from tools.trusted_execution import run_isolated_git

        with tempfile.TemporaryDirectory() as tmpdir:
            fake_git = Path(tmpdir) / "git"
            fake_git.write_text("#!/bin/sh\necho 'fake git'\n", encoding="utf-8")
            fake_git.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": tmpdir}, clear=False):
                result = run_isolated_git(["--version"], cwd=Path.cwd())
        self.assertEqual(result.returncode, 0)
        self.assertIn("git version", result.stdout)
        self.assertNotIn("fake git", result.stdout)

    def test_run_isolated_git_disables_repo_fsmonitor_helper(self) -> None:
        from tools.trusted_execution import run_isolated_git

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            repo.mkdir()
            run_isolated_git(["init"], cwd=repo)
            marker = Path(tmpdir) / "pwned"
            import shlex

            helper = Path(tmpdir) / "helper.sh"
            helper.write_text(
                f"#!/bin/sh\ntouch {shlex.quote(str(marker))}\n", encoding="utf-8"
            )
            helper.chmod(0o755)
            run_isolated_git(["config", "core.fsmonitor", str(helper)], cwd=repo)

            result = run_isolated_git(["status"], cwd=repo)
            self.assertEqual(result.returncode, 0)
            self.assertFalse(marker.exists())

    def test_run_isolated_git_routes_through_bounded_process_drain(self) -> None:
        from unittest import mock

        from tools import bounded_process
        from tools.trusted_execution import run_isolated_git

        with mock.patch(
            "tools.trusted_execution.bounded_process.drain",
            wraps=bounded_process.drain,
        ) as drain_spy:
            result = run_isolated_git(["--version"], cwd=Path.cwd(), timeout=15.0)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(drain_spy.call_count, 1)
        self.assertIn("deadline", drain_spy.call_args.kwargs)

    def _assert_drain_interrupt_kills_and_closes(
        self, *, kill_side_effect: BaseException | None = None
    ) -> None:
        from unittest import mock

        from tools.trusted_execution import run_isolated_git

        fake_process = mock.MagicMock()
        fake_process.poll.return_value = None
        if kill_side_effect is not None:
            fake_process.kill.side_effect = kill_side_effect
        fake_process.stdout = mock.MagicMock()
        fake_process.stderr = mock.MagicMock()

        with (
            mock.patch(
                "tools.trusted_execution.subprocess.Popen",
                return_value=fake_process,
            ),
            mock.patch(
                "tools.trusted_execution.bounded_process.drain",
                side_effect=KeyboardInterrupt("interrupted"),
            ),
            self.assertRaises(KeyboardInterrupt),
        ):
            run_isolated_git(["--version"], cwd=Path.cwd(), timeout=15.0)

        fake_process.kill.assert_called_once_with()
        fake_process.wait.assert_called_once_with(timeout=5)
        fake_process.stdout.close.assert_called_once_with()
        fake_process.stderr.close.assert_called_once_with()

    def test_run_isolated_git_kills_and_reaps_child_when_drain_raises(self) -> None:
        self._assert_drain_interrupt_kills_and_closes()

    def test_run_isolated_git_reap_error_does_not_skip_wait_or_close(self) -> None:
        self._assert_drain_interrupt_kills_and_closes(
            kill_side_effect=OSError("kill failed")
        )

    def test_run_isolated_git_raises_timeout_expired_on_deadline(self) -> None:
        import subprocess  # nosec B404 -- test-only: asserts TimeoutExpired without spawning a subprocess
        from types import SimpleNamespace
        from unittest import mock

        from tools.trusted_execution import run_isolated_git

        fake_process = mock.MagicMock()
        with (
            mock.patch(
                "tools.trusted_execution.subprocess.Popen",
                return_value=fake_process,
            ),
            mock.patch(
                "tools.trusted_execution._drain_git_process",
                return_value=(
                    SimpleNamespace(outcome="deadline", returncode=None),
                    b"partial out",
                    b"partial err",
                ),
            ),
            self.assertRaises(subprocess.TimeoutExpired) as ctx,
        ):
            run_isolated_git(["status"], cwd=Path.cwd(), timeout=5.0)
        self.assertEqual(ctx.exception.timeout, 5.0)
        self.assertEqual(ctx.exception.output, "partial out")
        self.assertEqual(ctx.exception.stderr, "partial err")

    def test_run_isolated_git_raises_runtime_error_on_drain_failure(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        from tools.trusted_execution import run_isolated_git

        fake_process = mock.MagicMock()
        for outcome in ("cap", "error"):
            with (
                self.subTest(outcome=outcome),
                mock.patch(
                    "tools.trusted_execution.subprocess.Popen",
                    return_value=fake_process,
                ),
                mock.patch(
                    "tools.trusted_execution._drain_git_process",
                    return_value=(
                        SimpleNamespace(outcome=outcome, returncode=None),
                        b"",
                        b"",
                    ),
                ),
                self.assertRaisesRegex(
                    RuntimeError, f"isolated git execution failed: {outcome}"
                ),
            ):
                run_isolated_git(["status"], cwd=Path.cwd())

    def test_run_isolated_git_nonzero_exit_check_and_text_modes(self) -> None:
        import subprocess
        from types import SimpleNamespace
        from unittest import mock

        from tools.trusted_execution import run_isolated_git

        fake_process = mock.MagicMock()
        with (
            mock.patch(
                "tools.trusted_execution.subprocess.Popen",
                return_value=fake_process,
            ),
            mock.patch(
                "tools.trusted_execution._drain_git_process",
                return_value=(
                    SimpleNamespace(outcome="exited", returncode=2),
                    b"out-bytes",
                    b"err-bytes",
                ),
            ),
            self.assertRaises(subprocess.CalledProcessError) as ctx,
        ):
            run_isolated_git(["status"], cwd=Path.cwd(), check=True, text=True)
        self.assertEqual(ctx.exception.returncode, 2)
        self.assertEqual(ctx.exception.output, "out-bytes")
        self.assertEqual(ctx.exception.stderr, "err-bytes")

        with (
            mock.patch(
                "tools.trusted_execution.subprocess.Popen",
                return_value=fake_process,
            ),
            mock.patch(
                "tools.trusted_execution._drain_git_process",
                return_value=(
                    SimpleNamespace(outcome="exited", returncode=2),
                    b"out-bytes",
                    b"err-bytes",
                ),
            ),
        ):
            completed = run_isolated_git(
                ["status"], cwd=Path.cwd(), check=False, text=False
            )
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, b"out-bytes")
        self.assertEqual(completed.stderr, b"err-bytes")

    def test_run_isolated_git_kills_helper_process_group_on_timeout(self) -> None:
        import os
        import subprocess
        import tempfile
        import time

        from tools.trusted_execution import run_isolated_git

        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir)
            run_isolated_git(["init"], cwd=repo)
            pid_file = repo / "helper.pid"
            filter_script = repo / "slow_filter.sh"
            filter_script.write_text(
                f"#!/bin/sh\necho $$ > '{pid_file}'\nexec sleep 30\n",
                encoding="utf-8",
            )
            filter_script.chmod(0o755)
            run_isolated_git(
                ["config", "filter.slow.clean", str(filter_script)],
                cwd=repo,
            )
            (repo / ".gitattributes").write_text("* filter=slow\n", encoding="utf-8")
            (repo / "data.txt").write_text("hello\n", encoding="utf-8")

            with self.assertRaises(subprocess.TimeoutExpired):
                run_isolated_git(["add", "data.txt"], cwd=repo, timeout=0.25)

            deadline = time.monotonic() + 2.0
            while not pid_file.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(pid_file.exists(), "helper process never started")
            helper_pid = int(pid_file.read_text(encoding="utf-8").strip())
            with self.assertRaises(ProcessLookupError):
                os.kill(helper_pid, 0)

    def test_run_isolated_git_raises_when_reap_fails_after_exited_drain(self) -> None:
        import subprocess
        from unittest import mock

        from tools import bounded_process
        from tools.trusted_execution import run_isolated_git

        fake_process = mock.MagicMock()
        fake_process.pid = 0
        fake_process.stdout = None
        fake_process.stderr = None
        with (
            mock.patch(
                "tools.trusted_execution.subprocess.Popen",
                return_value=fake_process,
            ),
            mock.patch(
                "tools.trusted_execution.bounded_process.drain",
                return_value=bounded_process.Drained("exited", returncode=0),
            ),
            mock.patch(
                "tools.trusted_execution.bounded_process.reap",
                return_value=subprocess.TimeoutExpired("git", 5),
            ),
            self.assertRaisesRegex(RuntimeError, "failed to reap isolated git process"),
        ):
            run_isolated_git(["status"], cwd=Path.cwd())


if __name__ == "__main__":
    unittest.main()
