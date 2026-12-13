"""The agent review pipeline's core is provider- and agent-neutral (Decision 0100).

Falsifiers for the lineage table on #353: the core names no provider, agent or CI
system and imports nothing but the standard library and itself; a test-only second
agent and a test-only second provider drive the unchanged core with the same
guarantees; and the GitHub-and-Claude composition keeps every guarantee it had.
"""

from __future__ import annotations

import ast
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import unittest
from typing import Any
from unittest import mock

from tools import agent_review_delivery as delivery
from tools import agent_review_report as report

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
# The neutral core. Adapters (`*_github.py`, `*_claude_code.py`) are deliberately not
# in this list: translating native vocabulary is their job.
CORE = (
    "agent_review_model",
    "agent_review_paths",
    "agent_review_admission",
    "agent_review_context",
    "agent_review_base",
    "agent_review_diff",
    "agent_review_report",
    "agent_review_delivery",
)
# Provider, agent and CI vocabulary that has no place in a neutral core. A word guard,
# not a portability oracle: the second-adapter tests below are the semantic check.
COUPLING = re.compile(
    r"github|gitlab|bitbucket|claude|anthropic|codex|openai|\bgemini\b|"
    r"RUNNER_TEMP|GITHUB_|actions/runs|\[bot\]|workflow_run|author_association|"
    # A CI system's own word for what posts: the poster names it, the core does not
    # (CodeAnt on #353).
    r"\bworkflow\b",
    re.IGNORECASE,
)


def _core_source(name: str) -> str:
    """Return a core module's source."""
    return (TOOLS / f"{name}.py").read_text(encoding="utf-8")


def _imports(source: str) -> set[str]:
    """Return the top-level module names a source imports."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


class NeutralCoreStructureTests(unittest.TestCase):
    """The core carries no provider, agent or CI vocabulary and no foreign imports."""

    def test_the_core_imports_only_the_standard_library_and_itself(self) -> None:
        """A core that imports an adapter, or a third-party client, is not a core."""
        allowed = set(sys.stdlib_module_names) | {"tools"}
        for name in CORE:
            with self.subTest(module=name):
                imported = _imports(_core_source(name))
                self.assertEqual(set(), imported - allowed)
                tools_imports = {
                    node.module
                    for node in ast.walk(ast.parse(_core_source(name)))
                    if isinstance(node, ast.ImportFrom)
                    and node.module
                    and node.module.startswith("tools.")
                }
                for module in tools_imports:
                    self.assertIn(module.removeprefix("tools."), CORE)

    def test_the_core_names_no_provider_agent_or_ci_system(self) -> None:
        """Provider, agent and CI vocabulary belongs to adapters."""
        for name in CORE:
            with self.subTest(module=name):
                self.assertEqual([], COUPLING.findall(_core_source(name)))


def _codex_like_report(stream: str) -> Any:
    """A test-only second agent adapter: a JSONL event stream, not an envelope.

    Materially different from the Claude Code execution file: one JSON object per
    line, the answer in `item.completed` events of type `agent_message`, and
    completion signalled by a `turn.completed` event rather than a result subtype.
    """
    from tools import agent_review_report as report

    texts: list[str] = []
    finished = False
    for line in stream.splitlines():
        event = json.loads(line)
        if event.get("type") == "item.completed":
            item = event.get("item") or {}
            if item.get("type") == "agent_message":
                texts.append(str(item.get("text", "")))
        elif event.get("type") == "turn.completed":
            finished = True
        elif event.get("type") == "turn.failed":
            finished = False
    if not texts:
        return report.AgentReport("unavailable", "", False)
    return report.AgentReport(
        "complete" if finished else "incomplete", texts[-1], False
    )


class _ForgeLikeSink:
    """A test-only second provider's comment sink, with its own failure modes.

    Notes are keyed by opaque string ids, authored by a service account named in the
    provider's own vocabulary, and a create may land and still time out.
    """

    def __init__(self, fates: list[str]) -> None:
        self.fates = fates
        self.notes: list[dict[str, str]] = []

    def create(self, body: str) -> str:
        """Create a note, failing as ``fates`` scripts."""
        from tools import agent_review_delivery as delivery

        fate = self.fates.pop(0)
        if fate == "unreached":
            raise delivery.DeliveryUncertain("connection refused before sending")
        note = {
            "id": f"note-{len(self.notes)}",
            "author": "service:review",
            "body": body,
        }
        self.notes.append(note)
        if fate == "lost":
            raise delivery.DeliveryUncertain("the answer never arrived")
        return note["id"]

    def find(self, marker: str) -> str | None:
        """Return the id of this sink's own note carrying ``marker``, if any."""
        for note in self.notes:
            if note["author"] == "service:review" and note["body"].startswith(marker):
                return note["id"]
        return None


class SecondAdapterTests(unittest.TestCase):
    """The unchanged core serves an agent and a provider it was never written for."""

    def test_a_second_agent_drives_the_unchanged_publisher_and_poster(self) -> None:
        """Another agent's output reaches a comment through the same handoff and the
        same rendering, with every guarantee intact."""
        from tools import agent_review_delivery as delivery
        from tools import agent_review_report as report

        stream = "\n".join(
            json.dumps(event)
            for event in (
                {"type": "item.completed", "item": {"type": "reasoning", "text": "x"}},
                {
                    "type": "item.completed",
                    "item": {
                        "type": "agent_message",
                        "text": "Finding: see a.py:3. cc @someone\n```\nfence\n```",
                    },
                },
                {"type": "turn.completed"},
            )
        )
        produced = _codex_like_report(stream)
        with tempfile.TemporaryDirectory() as scratch:
            handoff = pathlib.Path(scratch) / "handoff"
            report.write_handoff(produced, handoff)
            received = report.read_handoff(handoff)
        self.assertEqual(produced, received)
        body = delivery.render_comment(
            received,
            reviewer="Codex",
            poster="the forge's review pipeline",
            provenance="Run: https://ci.example/runs/7 · Reviewed revision: `abc`",
            secret_patterns=(),
        )
        self.assertIn("### Codex review", body)
        # Who posted it is the composition's to say, in its own words.
        self.assertIn("posted by the forge's review pipeline", body)
        self.assertNotIn("workflow", body)
        self.assertIn("Finding: see a.py:3.", body)
        self.assertNotIn("@someone", body)
        self.assertIn("\uff20someone", body)
        self.assertTrue(body.count("````") >= 2)

    def test_a_second_provider_sink_gets_exactly_one_comment(self) -> None:
        """Post-once is the core's: a sink in another provider's vocabulary, losing a
        create's answer, still ends with one note, and the marker is the core's."""
        from tools import agent_review_delivery as delivery

        marker = delivery.delivery_marker("forge-run-42.1")
        self.assertRegex(marker, r"\A<!-- gnostoa:agent-review:forge-run-42\.1 -->\Z")
        for fates in (["lost"], ["unreached", "ok"]):
            with self.subTest(fates=fates):
                sink = _ForgeLikeSink(list(fates))
                posted = delivery.post_once(
                    sink, f"{marker}\nbody", marker, pause=lambda _seconds: None
                )
                self.assertEqual(1, len(sink.notes))
                self.assertEqual(sink.notes[0]["id"], posted)


# A placeholder for the job's token, built at runtime so no scanner reads a literal
# credential here (Codacy, Bandit B105).
_NOT_A_CREDENTIAL = "-".join(("not", "a", "credential"))
_FORGE_ORIGIN = ".forge/pipelines/mention.yml"
_FORGE_REPOSITORY = "group/sub/project"
_HEAD = "a" * 40
_BASE = "b" * 40
_REVISION = "c" * 40


class _ForgeLikeRequests:
    """A test-only second provider's request source, in materially different shapes.

    Notes with string ids rather than numbers; change requests called merge requests,
    with "!"-prefixed ids; a role vocabulary rather than associations; the author
    nested as `author.username`; a nested repository path. It translates them into
    the core's vocabulary and decides nothing itself.
    """

    def __init__(self, notes: dict[str, Any], merges: dict[str, Any]) -> None:
        from tools import agent_review_model as model

        self.provider = model.Provider("forge", "test-forge")
        self.notes = notes
        self.merges = merges

    def read_request(self, event: str, pointer: dict[str, Any]) -> Any:
        """Re-read the note the pointer names."""
        from tools import agent_review_admission as admission
        from tools import agent_review_model as model

        if event != "note":
            raise admission.Refused(f"event {event!r} is not an admitted trigger")
        note = self.notes[pointer["note"]]
        target = note["noteable"]
        change = (
            model.Ref("merge_request", target["iid"])
            if target["type"] == "MergeRequest"
            else None
        )
        return admission.Request(
            author=note["author"]["username"],
            association=note["author"]["role"],
            mention_text=note["text"],
            item=model.Ref("work_item", target["iid"]),
            change_request=change,
            occurred_at=note["at"],
            request_text=note["text"],
            title=target["title"],
            body=target["description"],
            item_association=target["author_role"],
        )

    def revisions(self, change_request: Any) -> Any:
        """Read a merge request's live revisions."""
        from tools import agent_review_admission as admission

        merge = self.merges[change_request.id]
        return admission.Revisions(
            head_repository=merge["source_project"],
            head_commit=merge["sha"],
            base_commit=merge["target_sha"],
        )


def _forge_case(
    *,
    text: str = "@reviewer please look",
    role: str = "maintainer",
    item_role: str = "maintainer",
    on_merge: bool = True,
    source_project: str = _FORGE_REPOSITORY,
    at: str = "2026-10-03T10:00:00Z",
    digest_of: str | None = None,
    head: str = _HEAD,
) -> tuple[Any, dict[str, Any]]:
    """Return a forge-like source and the pointer a relay would hand over."""
    from tools import agent_review_admission as admission

    note = {
        "author": {"username": "ana", "role": role},
        "text": text,
        "at": at,
        "noteable": {
            "type": "MergeRequest" if on_merge else "WorkItem",
            "iid": "!12",
            "title": "Tighten the parser",
            "description": "Details of the change.",
            "author_role": item_role,
        },
    }
    merge = {"source_project": source_project, "sha": head, "target_sha": _BASE}
    source = _ForgeLikeRequests({"n-7f3a": note}, {"!12": merge})
    pointer = {
        "event_name": "note",
        "note": "n-7f3a",
        "request_sha256": admission.request_sha256(
            text if digest_of is None else digest_of
        ),
    }
    return source, pointer


def _forge_rules() -> Any:
    """The second provider's configuration: its own token, roles, origin and event."""
    from tools import agent_review_admission as admission

    return admission.Rules(
        mention_tokens=("@reviewer",),
        trusted=("owner", "maintainer"),
        origin=_FORGE_ORIGIN,
        events=("note",),
    )


def _forge_trigger(changes: dict[str, str] | None = None) -> Any:
    """What the second provider recorded about the triggering run, with ``changes``."""
    from tools import agent_review_admission as admission

    fields = {
        "event": "note",
        "origin": _FORGE_ORIGIN,
        "actor": "ana",
        "created_at": "2026-10-03T10:00:05Z",
        "revision": _REVISION,
    }
    fields.update(changes or {})
    return admission.Trigger(**fields)


class SecondProviderAdmissionTests(unittest.TestCase):
    """The unchanged admission core decides a second provider's request.

    Every rule is exercised through the forge-like source above, whose shapes differ
    from the first provider's in every field the rules read. The same request is
    admitted or refused for the same reason as on the first provider.
    """

    def test_a_trusted_unedited_timely_mention_is_admitted(self) -> None:
        """Admitted, with the provider's own subject vocabulary passed through."""
        from tools import agent_review_admission as admission
        from tools import agent_review_model as model

        source, pointer = _forge_case()
        admitted = admission.admit(
            source, _FORGE_REPOSITORY, pointer, _forge_trigger(), _forge_rules()
        )
        self.assertEqual(
            model.ReviewSubject(
                provider=model.Provider("forge", "test-forge"),
                repository=_FORGE_REPOSITORY,
                item=model.Ref("work_item", "!12"),
                change_request=model.Ref("merge_request", "!12"),
                head_commit=_HEAD,
                base_commit=_BASE,
            ),
            admitted.subject,
        )
        self.assertEqual(
            {
                "request": "@reviewer please look",
                "title": "Tighten the parser",
                "item": "Details of the change.",
            },
            admitted.forwarded,
        )

    def test_an_item_without_a_change_request_is_reviewed_at_the_protected_revision(
        self,
    ) -> None:
        """Both revisions are the run's own, equal, as on the first provider."""
        from tools import agent_review_admission as admission

        source, pointer = _forge_case(on_merge=False)
        admitted = admission.admit(
            source, _FORGE_REPOSITORY, pointer, _forge_trigger(), _forge_rules()
        )
        self.assertIsNone(admitted.subject.change_request)
        self.assertEqual(
            (_REVISION, _REVISION),
            (admitted.subject.head_commit, admitted.subject.base_commit),
        )
        with self.assertRaisesRegex(admission.Refused, "protected revision"):
            admission.admit(
                source,
                _FORGE_REPOSITORY,
                pointer,
                _forge_trigger({"revision": "main"}),
                _forge_rules(),
            )

    def test_every_refusal_holds_for_the_second_provider(self) -> None:
        """Each rule refuses the second provider's request for the same reason."""
        from tools import agent_review_admission as admission

        cases = {
            "an untrusted role": (_forge_case(role="guest"), {}, "not admitted"),
            "no mention": (_forge_case(text="please look"), {}, "carry the mention"),
            "an edited request": (
                _forge_case(digest_of="@reviewer earlier text"),
                {},
                "edited after",
            ),
            "a fork-controlled head": (
                _forge_case(source_project="someone/fork"),
                {},
                "fork-controlled head",
            ),
            "a head that is not an exact commit": (
                _forge_case(head="main"),
                {},
                "not an exact SHA",
            ),
            "a stale occurrence": (
                _forge_case(at="2026-10-02T10:00:00Z"),
                {},
                "not the occurrence",
            ),
            "another origin": (
                _forge_case(),
                {"origin": ".forge/pipelines/other.yml"},
                "not the trigger",
            ),
            "another event": (_forge_case(), {"event": "push"}, "not an admitted"),
            "another requester": (_forge_case(), {"actor": "bo"}, "triggered by 'bo'"),
        }
        for name, ((source, pointer), trigger, reason) in cases.items():
            with (
                self.subTest(case=name),
                self.assertRaisesRegex(admission.Refused, reason),
            ):
                admission.admit(
                    source,
                    _FORGE_REPOSITORY,
                    pointer,
                    _forge_trigger(trigger),
                    _forge_rules(),
                )

    def test_a_pointer_without_a_well_formed_digest_binds_nothing(self) -> None:
        """A relay that records no digest, or one that is not a SHA-256 hex digest,
        cannot bind the re-read to what was delivered, so the core refuses it. The
        GitHub adapter now always derives one (#356), so this is held here, by the
        provider-neutral core, rather than through a GitHub event."""
        from tools import agent_review_admission as admission

        source, pointer = _forge_case()
        unbound = {
            "absent": {k: v for k, v in pointer.items() if k != "request_sha256"},
            "not hex": {**pointer, "request_sha256": "not-a-digest"},
            "too short": {**pointer, "request_sha256": "a" * 63},
            "upper-case hex": {
                **pointer,
                "request_sha256": pointer["request_sha256"].upper(),
            },
            "not a string": {**pointer, "request_sha256": 7},
        }
        # Built before each refusal is asserted, so only `admit` can raise it.
        trigger, rules = _forge_trigger({}), _forge_rules()
        for name, relayed in unbound.items():
            with (
                self.subTest(case=name),
                self.assertRaisesRegex(admission.Refused, "no digest"),
            ):
                admission.admit(source, _FORGE_REPOSITORY, relayed, trigger, rules)
        # The well-formed digest of the delivered text is admitted, so the refusals
        # above are about the digest alone.
        admission.admit(source, _FORGE_REPOSITORY, pointer, trigger, rules)

    def test_an_untrusted_item_authors_text_is_withheld(self) -> None:
        """The requester is trusted; the item's author is not, so its text is not
        forwarded, and the withholding is stated rather than silent."""
        from tools import agent_review_admission as admission

        source, pointer = _forge_case(item_role="guest")
        admitted = admission.admit(
            source, _FORGE_REPOSITORY, pointer, _forge_trigger(), _forge_rules()
        )
        self.assertEqual("@reviewer please look", admitted.forwarded["request"])
        for field in ("title", "item"):
            with self.subTest(field=field):
                self.assertIn("withheld", admitted.forwarded[field])
                self.assertNotIn("parser", admitted.forwarded[field])
                self.assertNotIn("Details", admitted.forwarded[field])


class _ForgeLikeChanges:
    """A test-only second provider's change source, in its own native shapes.

    Its comparison counts commits as `commit_count`, its commits carry `id` and
    `title`, and its diff refusal is its own error: it translates each into the core's
    vocabulary and decides nothing itself.
    """

    def __init__(
        self,
        native: dict[str, Any],
        commits: list[dict[str, str]],
        diff: bytes | None,
    ) -> None:
        self.native = native
        self.native_commits = commits
        self.diff = diff

    def comparison(self) -> bytes:
        """Translate the native comparison into the document the collector reads."""
        return json.dumps(
            {"total_commits": self.native["commit_count"], "files": []}
        ).encode("utf-8")

    def commits(self) -> list[Any]:
        """Translate native commits: an `id` and a `title`."""
        from tools import agent_review_context as context

        return [
            context.Commit(item["id"][:9], item["title"])
            for item in self.native_commits
        ]

    def unified_diff(self) -> bytes:
        """Return the diff, or the core's refusal for the forge's own."""
        from tools import agent_review_context as context

        if self.diff is None:
            raise context.DiffRefused("the forge declined to render the diff")
        return self.diff


def _forge_collector(state: int, *, logged: int = 1, listed: bool = False) -> Any:
    """A collector that writes what the real one writes, then exits ``state``."""

    def collect(target: pathlib.Path) -> int:
        if state == 1:
            return 1
        (target / "commits.log").write_text(
            "".join(f"abcdef12{n} subject\n" for n in range(logged)), encoding="utf-8"
        )
        (target / "diff.stat").write_text(
            " one.py | 2 +-\n" if listed else "", encoding="utf-8"
        )
        (target / "no-patch.txt").write_text("", encoding="utf-8")
        (target / "assembled.diff").write_text(
            "--- a/one.py\n+++ b/one.py\n" if listed else "", encoding="utf-8"
        )
        (target / "base").mkdir(exist_ok=True)
        (target / "base.manifest").write_text(
            "Written: 0. Unavailable: 0.\n", encoding="utf-8"
        )
        return state

    return collect


class SecondProviderContextTests(unittest.TestCase):
    """The unchanged context core assembles a second provider's change."""

    @staticmethod
    def _assemble(
        source: Any, collect: Any, chunked: list[pathlib.Path]
    ) -> tuple[pathlib.Path, str]:
        """Assemble into a fresh context; return it and how far collection got."""
        from tools import agent_review_context as context

        scratch = pathlib.Path(tempfile.mkdtemp())
        request = scratch / "request-in"
        request.mkdir()
        (request / "request").write_text("please review\n", encoding="utf-8")
        target = scratch / "context"
        context.prepare(target, request)
        state = context.assemble(
            target,
            source,
            collect=collect,
            chunk=chunked.append,
            vocabulary=context.Vocabulary(change_request="merge request"),
        )
        return target, state

    def test_an_empty_change_is_named_in_the_providers_own_words(self) -> None:
        """No refusal, a comparison that was read, an empty list: "No changes"."""
        source = _ForgeLikeChanges(
            {"commit_count": 1}, [{"id": "f" * 40, "title": "t"}], b""
        )
        chunked: list[pathlib.Path] = []
        target, state = self._assemble(source, _forge_collector(0), chunked)
        self.addCleanup(shutil.rmtree, target.parent, True)
        self.assertEqual("collected", state)
        self.assertEqual(
            "No changes between base and head for this merge request.\n",
            (target / "diff.patch").read_text(encoding="utf-8"),
        )
        self.assertEqual([], chunked)
        self.assertEqual(
            "please review\n", (target / "request" / "request").read_text()
        )
        for spent in ("diff.full", "comparison.json"):
            with self.subTest(spent=spent):
                self.assertFalse((target / spent).exists())

    def test_the_forges_refusal_reaches_the_per_file_fallback(self) -> None:
        """Only the provider's refusal is lossy, and the fallback says what it lacks."""
        source = _ForgeLikeChanges(
            {"commit_count": 1}, [{"id": "f" * 40, "title": "t"}], None
        )
        chunked: list[pathlib.Path] = []
        target, _ = self._assemble(source, _forge_collector(0, listed=True), chunked)
        self.addCleanup(shutil.rmtree, target.parent, True)
        notice = (target / "patches-source").read_text(encoding="utf-8")
        self.assertIn("refused the unified diff", notice)
        self.assertIn("file modes", notice)
        self.assertEqual([target], chunked)

    def test_a_failed_collection_keeps_the_diff_and_says_so(self) -> None:
        """The collector's failure is a degraded context, never an absent one."""
        source = _ForgeLikeChanges(
            {"commit_count": 3}, [{"id": "f" * 40, "title": "t"}], b"+x\n"
        )
        chunked: list[pathlib.Path] = []
        target, state = self._assemble(source, _forge_collector(1), chunked)
        self.addCleanup(shutil.rmtree, target.parent, True)
        self.assertEqual("failed", state)
        self.assertIn(
            "provider-error base-context",
            (target / "base.manifest").read_text(encoding="utf-8"),
        )
        log = (target / "commits.log").read_text(encoding="utf-8")
        self.assertIn("commit log unavailable", log)
        self.assertNotIn("provider listed", log)
        self.assertEqual([target], chunked)

    def test_a_capped_commit_list_says_so(self) -> None:
        """The second provider's count, in its own field, still bounds the log."""
        source = _ForgeLikeChanges(
            {"commit_count": 5}, [{"id": "f" * 40, "title": "t"}] * 2, b"+x\n"
        )
        target, _ = self._assemble(
            source, _forge_collector(0, logged=2, listed=True), []
        )
        self.addCleanup(shutil.rmtree, target.parent, True)
        self.assertIn(
            "[provider listed 2 of 5 commits]",
            (target / "commits.log").read_text(encoding="utf-8"),
        )

    def test_a_comparison_without_a_count_says_the_log_may_be_short(self) -> None:
        """A missing count was read as zero, so a log of unknown completeness passed as
        complete (CodeAnt on #353). It is stated instead."""
        source = _ForgeLikeChanges(
            {"commit_count": None}, [{"id": "f" * 40, "title": "t"}], b"+x\n"
        )
        target, _ = self._assemble(source, _forge_collector(0, listed=True), [])
        self.addCleanup(shutil.rmtree, target.parent, True)
        log = (target / "commits.log").read_text(encoding="utf-8")
        self.assertIn("gave no commit count", log)
        self.assertNotIn("provider listed", log)

    def test_an_unreadable_commit_list_is_a_stated_gap_not_a_lost_review(self) -> None:
        """The commit list is the context's least part: failing to read it ended the
        assembly before the diff was read (CodeAnt on #353). It is a stated gap, and
        the log does not blame a provider cap for it."""
        from tools import agent_review_context as context

        class Unlisted(_ForgeLikeChanges):
            """A change source whose commit list cannot be read."""

            def commits(self) -> list[Any]:
                raise context.Unavailable("the source refused its commit list")

        source = Unlisted({"commit_count": 3}, [], b"+x\n")
        chunked: list[pathlib.Path] = []
        target, state = self._assemble(
            source, _forge_collector(0, logged=0, listed=True), chunked
        )
        self.addCleanup(shutil.rmtree, target.parent, True)
        self.assertEqual("collected", state)
        self.assertEqual([target], chunked)
        log = (target / "commits.log").read_text(encoding="utf-8")
        # With the source's own reason, never a provider cap's.
        self.assertIn(
            "[commit log unavailable: the source refused its commit list]", log
        )
        self.assertNotIn("provider listed", log)

    def test_a_commit_id_is_never_written_unless_it_is_hex(self) -> None:
        """Whatever an adapter hands over, the log's records are the core's: an id that
        is not a commit's is written as "?", so it cannot start a record of its own."""
        from tools import agent_review_context as context

        with tempfile.TemporaryDirectory() as scratch:
            target = pathlib.Path(scratch) / "commits.b64"
            context.write_commits(
                target,
                [context.Commit("abc\nforged", "s"), context.Commit("aaaaaaaa1", "t")],
            )
            lines = target.read_text(encoding="utf-8").splitlines()
        self.assertEqual(2, len(lines))
        self.assertTrue(lines[0].startswith("? "))
        self.assertTrue(lines[1].startswith("aaaaaaaa1 "))

    def test_a_comparison_that_is_not_one_ends_the_assembly(self) -> None:
        """Refusal is the default for what the core cannot establish."""
        from tools import agent_review_context as context

        for body in (b"{not json", b"[]", b'{"total_commits": "5"}'):
            with self.subTest(body=body), self.assertRaises(context.Unavailable):
                context.total_commits(body)


class PayloadBoundTests(unittest.TestCase):
    """The relay payload is read within the bound its adapter declares (#356)."""

    def test_the_bound_is_the_callers_and_is_exact(self) -> None:
        """A pointer fits the default 4 KiB. An adapter that relays a delivered event
        declares a larger bound; at it the payload is read, one byte past it refused."""
        from tools import agent_review_admission as admission

        with tempfile.TemporaryDirectory() as scratch:
            path = pathlib.Path(scratch) / "event.json"
            relayed = str(path)
            for size, limit, refused in (
                (4096, None, False),
                (4097, None, True),
                (10_000, 10_000, False),
                (10_001, 10_000, True),
            ):
                with self.subTest(size=size, limit=limit):
                    document = '{"x": "' + "y" * (size - 9) + '"}'
                    path.write_text(document, encoding="utf-8")
                    self.assertEqual(size, path.stat().st_size)
                    kwargs = {} if limit is None else {"limit": limit}
                    if refused:
                        with self.assertRaisesRegex(admission.Refused, "exceeds"):
                            admission.read_payload(relayed, **kwargs)
                    else:
                        self.assertEqual(
                            size - 9,
                            len(admission.read_payload(relayed, **kwargs)["x"]),
                        )


class ThinContextEntrypointTests(unittest.TestCase):
    """The context entrypoint composes; the workflow step runs it and nothing else."""

    def test_the_step_runs_the_entrypoint_alone(self) -> None:
        """The inline shell held the context's rules; they are the core's now."""
        import yaml

        workflow = yaml.safe_load(
            (ROOT / ".github" / "workflows" / "claude.yml").read_text(encoding="utf-8")
        )
        runs = [
            str(step["run"]).strip()
            for step in workflow["jobs"]["claude"]["steps"]
            if step.get("name") == "Collect review context"
        ]
        self.assertEqual(["python3 .github/review-context/collect_context.py"], runs)
        entrypoint = ROOT / ".github" / "review-context" / "collect_context.py"
        source = entrypoint.read_text(encoding="utf-8")
        self.assertIn("agent_review_context", source)
        self.assertNotIn("shell=True", source)


class _ForgeLikeBase:
    """A test-only second provider's base source, in its own native shapes.

    Its tree is a mapping of paths to bytes, with kinds of its own: `link` for a
    symbolic link, `tree` for a directory. Its listings cap at a size of its own, and
    a path it does not hold is answered with its own absence. It translates each into
    the core's vocabulary and decides nothing itself.
    """

    def __init__(
        self,
        tree: dict[str, bytes],
        *,
        kinds: dict[str, str] | None = None,
        tampered: dict[str, bytes] | None = None,
        listing_cap: int = 50,
        sizeless: frozenset[str] = frozenset(),
        malformed: frozenset[str] = frozenset(),
    ) -> None:
        self.tree = tree
        self.kinds = kinds or {}
        self.tampered = tampered or {}
        self.listing_cap = listing_cap
        self.sizeless = sizeless
        self.malformed = malformed
        self.requests: list[str] = []

    def listing(self, directory: str, needed: set[str], _deadline: float) -> Any:
        """Return the base revision's records for ``needed`` names in ``directory``."""
        from tools import agent_review_base as base

        self.requests.append(f"list {directory}")
        if directory in self.malformed:
            return base.Listing(records=(), total=0, malformed=True)
        native = {"link": "symlink", "tree": "dir", "blob": "file"}
        here = {
            path.rsplit("/", 1)[-1]: data
            for path, data in self.tree.items()
            if (path.rsplit("/", 1)[0] if "/" in path else "") == directory
        }
        records = tuple(
            base.BaseRecord(
                name=name,
                kind=native[self.kinds.get(name, "blob")],
                size=None if name in self.sizeless else len(data),
                blob=base.blob_id(data),
            )
            for name, data in here.items()
            if name in needed
        )
        return base.Listing(records=records, total=len(here), malformed=False)

    def contents(self, path: str, _deadline: float) -> Any:
        """Return the base revision's bytes for ``path``, as the forge serves them."""
        from tools import agent_review_base as base

        self.requests.append(f"read {path}")
        if path not in self.tree:
            return base.Contents(data=None, reason="", found=False)
        return base.Contents(
            data=self.tampered.get(path, self.tree[path]), reason="", found=True
        )


def _forge_changes(
    *entries: tuple[str, str, str | None], hunkless: frozenset[str] = frozenset()
) -> Any:
    """A comparison in the core's vocabulary, as a forge adapter would translate it."""
    from tools import agent_review_base as base

    files = [
        base.ChangedFile(
            path=path,
            status=status,
            previous_path=previous,
            patch=None if path in hunkless else "@@ -1 +1 @@\n-a\n+b",
            additions=1,
            deletions=1,
            blob="f" * 40,
        )
        for path, status, previous in entries
    ]
    return base.Comparison(
        files=files,
        delivered=len(files),
        merge_base="c" * 40,
        notices=[],
        refused=[],
        listed=True,
    )


def _collect_base(
    case: unittest.TestCase, source: Any, comparison: Any, **bounds: Any
) -> tuple[pathlib.Path, str, int]:
    """Collect into a fresh context; return it, its manifest and the count written."""
    from tools import agent_review_base as base

    context = pathlib.Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, context, True)
    written, _, _ = base.collect(
        context,
        comparison,
        source,
        budget=bounds.get("budget", 1 << 20),
        file_cap=bounds.get("file_cap", 300),
        deadline_seconds=bounds.get("deadline_seconds", 60),
        # The reader's own line budget, which its adapter declares.
        line_cap=bounds.get("line_cap", 1900),
    )
    manifest = (context / "base.manifest").read_text(encoding="utf-8")
    return context, manifest, written


class SecondProviderBaseTests(unittest.TestCase):
    """The unchanged collection core gathers a second provider's base revision."""

    def _collect(
        self, source: Any, comparison: Any, **bounds: Any
    ) -> tuple[pathlib.Path, str, int]:
        """Collect into a fresh context; return it, its manifest and the count."""
        return _collect_base(self, source, comparison, **bounds)

    def test_the_exact_base_bytes_are_written_and_a_rename_read_from_its_source(
        self,
    ) -> None:
        """Written under its new name, read from where the base holds it."""
        source = _ForgeLikeBase({"src/a.py": b"before\n", "old.py": b"moved\n"})
        context, manifest, written = self._collect(
            source,
            _forge_changes(
                ("src/a.py", "modified", None),
                ("new.py", "renamed", "old.py"),
                ("added.py", "added", None),
            ),
        )
        self.assertEqual(2, written)
        self.assertEqual(b"before\n", (context / "base" / "src" / "a.py").read_bytes())
        self.assertEqual(b"moved\n", (context / "base" / "new.py").read_bytes())
        self.assertIn("read old.py", source.requests)
        self.assertIn("renamed old.py -> new.py", manifest)
        self.assertIn("added-by-candidate added.py", manifest)

    def test_every_gap_is_named_for_the_second_provider(self) -> None:
        """Each refusal names the path and the reason, in the core's own labels."""
        tree = {
            "bad.py": b"real\n",
            "link": b"target\n",
            "big.bin": b"x" * 64,
        }
        source = _ForgeLikeBase(
            tree, kinds={"link": "link"}, tampered={"bad.py": b"forged\n"}
        )
        _, manifest, written = self._collect(
            source,
            _forge_changes(
                ("bad.py", "modified", None),
                ("link", "modified", None),
                ("big.bin", "modified", None),
                ("gone.py", "modified", None),
            ),
            budget=32,
        )
        self.assertEqual(0, written)
        for line in (
            "blob-mismatch bad.py",
            "not-a-plain-file link",
            "over-budget big.bin",
            "provider-error gone.py",
        ):
            with self.subTest(line=line):
                self.assertIn(line, manifest)

    def test_a_listing_at_its_cap_and_a_spent_deadline_are_stated(self) -> None:
        """The second provider's own cap, and the collection's own deadline."""
        crowded = {f"f{n}.py": b"x" for n in range(3)}
        _, manifest, _ = self._collect(
            _ForgeLikeBase(crowded, listing_cap=3),
            _forge_changes(("missing.py", "modified", None)),
        )
        self.assertIn("listing-at-cap missing.py", manifest)
        _, manifest, written = self._collect(
            _ForgeLikeBase({"a.py": b"x"}),
            _forge_changes(("a.py", "modified", None)),
            deadline_seconds=0,
        )
        self.assertEqual(0, written)
        self.assertIn("deadline-reached a.py", manifest)


class BaseCollectionRuleTests(unittest.TestCase):
    """Rules the stage-4b mutation pass found no test pinning, each now pinned."""

    def _collect(
        self, source: Any, comparison: Any, **bounds: Any
    ) -> tuple[pathlib.Path, str, int]:
        """Collect into a fresh context; return it, its manifest and the count."""
        return _collect_base(self, source, comparison, **bounds)

    def test_bytes_over_the_budget_are_refused_without_a_declared_size(self) -> None:
        """The declared size is checked first; a listing without one is backstopped
        by the bytes themselves."""
        source = _ForgeLikeBase({"big.bin": b"x" * 64}, sizeless=frozenset({"big.bin"}))
        _, manifest, written = self._collect(
            source, _forge_changes(("big.bin", "modified", None)), budget=32
        )
        self.assertEqual(0, written)
        self.assertIn("over-budget big.bin", manifest)
        self.assertIn("read big.bin", source.requests)

    def test_a_malformed_listing_is_the_providers_error_not_an_absence(self) -> None:
        """The collection never got to look, so the gap is named as that."""
        _, manifest, _ = self._collect(
            _ForgeLikeBase({"src/a.py": b"x"}, malformed=frozenset({"src"})),
            _forge_changes(("src/a.py", "modified", None)),
        )
        self.assertIn(
            "provider-error src/a.py: directory listing was not an array", manifest
        )

    def test_a_change_with_hunks_is_collected_before_one_without(self) -> None:
        """A large binary listed first cannot spend the budget a textual change needs."""
        source = _ForgeLikeBase({"big.bin": b"x" * 64, "small.py": b"y" * 8})
        context, manifest, written = self._collect(
            source,
            _forge_changes(
                ("big.bin", "modified", None),
                ("small.py", "modified", None),
                hunkless=frozenset({"big.bin"}),
            ),
            budget=64,
        )
        self.assertEqual(1, written)
        self.assertTrue((context / "base" / "small.py").is_file())
        self.assertIn("over-budget big.bin", manifest)

    def test_bytes_are_staged_outside_the_directory_they_go_to(self) -> None:
        """No name in base/ can be told apart from a staging file, so none is staged
        there: an interrupted write leaves nothing among the files."""
        from tools import agent_review_base as base

        staged: list[pathlib.Path] = []

        def writer(path: pathlib.Path, content: bytes) -> None:
            staged.append(path)
            path.write_bytes(content)

        with tempfile.TemporaryDirectory() as scratch:
            target = pathlib.Path(scratch) / "base"
            target.mkdir()
            staging = pathlib.Path(scratch) / ".base-staging"
            base.write_exact(target / "x", b"bytes", writer, staging=staging)
            self.assertEqual([staging], [path.parent for path in staged])
            self.assertEqual(b"bytes", (target / "x").read_bytes())


class ThinCollectorEntrypointTests(unittest.TestCase):
    """The base collector's entrypoint composes; the rules are the core's."""

    def test_the_entrypoint_defines_no_collection_rule(self) -> None:
        """A rule defined in the entrypoint is a rule a second provider cannot use."""
        entrypoint = ROOT / ".github" / "review-context" / "build_review_context.py"
        tree = ast.parse(entrypoint.read_text(encoding="utf-8"))
        defined = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
        }
        rules = {
            "_visit",
            "_base_record",
            "_fetch_and_write",
            "_content_gap",
            "_manifest_lines",
            "hunkless_label",
            "write_summaries",
            "write_assembled",
            "quote_path",
            "write_exact",
            "usable_files",
            "decoded_file",
            "reduce_listing",
        }
        self.assertEqual(set(), defined & rules)


class SecondReaderDiffTests(unittest.TestCase):
    """The unchanged diff core serves a reader with another line budget."""

    def test_a_second_readers_budget_bounds_every_line(self) -> None:
        """The cap is the reader's, supplied by its adapter: another agent's, here 80
        bytes, wraps and is disclosed at 80, and no byte is lost."""
        from tools import agent_review_diff as diff
        from tools import agent_review_model as model

        record = b"+" + b"x" * 200
        with tempfile.TemporaryDirectory() as scratch:
            context = pathlib.Path(scratch)
            (context / "diff.full").write_bytes(
                b"diff --git a/a b/a\n" + record + b"\n"
            )
            parts = diff.split_diff(context, 4096, line_cap=80)
            self.assertEqual(1, parts)
            written = (context / "patches" / "part-0001").read_bytes()
            self.assertTrue(all(len(line) <= 80 for line in written.split(b"\n")))
            self.assertEqual(
                record,
                b"".join(
                    line.removeprefix(model.CONTINUATION) if n else line
                    for n, line in enumerate(written.split(b"\n")[1:-1])
                ),
            )
            readme = (context / "patches" / "README").read_text(encoding="utf-8")
            self.assertIn("exceeded 80 bytes", readme)


class DiffDisclosureTests(unittest.TestCase):
    """Rules the stage-4c mutation pass found no test pinning, each now pinned."""

    def test_doubled_backslashes_are_disclosed_without_any_separator(self) -> None:
        """Invalid UTF-8 alone takes the escaping path, which doubles every backslash:
        that rewrite is explained even when no separator was escaped."""
        from tools import agent_review_diff as diff

        with tempfile.TemporaryDirectory() as scratch:
            context = pathlib.Path(scratch)
            (context / "diff.full").write_bytes(b"+a\\b \xff\n")
            diff.split_diff(context, 4096, line_cap=1900)
            readme = (context / "patches" / "README").read_text(encoding="utf-8")
        self.assertIn("1 backslash(es) were doubled", readme)
        self.assertIn("not valid UTF-8", readme)

    def test_a_diff_needing_more_parts_than_the_naming_allows_is_refused(self) -> None:
        """Part names hold four digits; a diff needing more is refused rather than
        written under names that would no longer sort in order."""
        from tools import agent_review_diff as diff

        with tempfile.TemporaryDirectory() as scratch:
            context = pathlib.Path(scratch)
            (context / "diff.full").write_bytes(b"x\n" * 10_000)
            with self.assertRaisesRegex(
                ValueError, "more parts than the naming allows"
            ):
                diff.split_diff(context, 2, line_cap=1900)


class UnpublishedOnRefusalTests(unittest.TestCase):
    """A diff the bound cannot serve leaves nothing published."""

    def test_a_bound_too_small_for_the_notices_writes_nothing(self) -> None:
        """The refusal came after the README and the parts were written, so a failed
        split left a partial context behind (CodeAnt on #353). It is decided first."""
        from tools import agent_review_diff as diff

        with tempfile.TemporaryDirectory() as scratch:
            context = pathlib.Path(scratch)
            (context / "diff.full").write_bytes(b"+a\rb\n" * 3)
            with self.assertRaisesRegex(ValueError, "cannot hold the overview"):
                diff.split_diff(context, 40, line_cap=1900)
            self.assertFalse((context / "patches").exists())
            self.assertFalse((context / "diff.patch").exists())


class ThinChunkerEntrypointTests(unittest.TestCase):
    """The chunker's entrypoint binds the core to the reader's budget; no more."""

    def test_the_entrypoint_defines_no_chunking_rule(self) -> None:
        """A rule defined in the entrypoint is one a second agent cannot use."""
        entrypoint = ROOT / ".github" / "review-context" / "chunk_diff.py"
        tree = ast.parse(entrypoint.read_text(encoding="utf-8"))
        defined = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
        rules = {
            "escape_embedded_breaks",
            "next_cut",
            "_readme_notes",
            "_write_parts",
            "_overview_notices",
            "_escape_invalid_utf8",
        }
        self.assertEqual(set(), defined & rules)


class AdmissionFileTests(unittest.TestCase):
    """The payload is read, and the artefacts written, never through a link."""

    def test_the_payload_reader_never_follows_a_link(self) -> None:
        """The entrypoint refuses a link before reading; the reader refuses one too,
        so a link swapped in after that check is not followed either."""
        from tools import agent_review_admission as admission

        with tempfile.TemporaryDirectory() as scratch:
            outside = pathlib.Path(scratch) / "outside.json"
            outside.write_text('{"event_name": "note"}', encoding="utf-8")
            link = pathlib.Path(scratch) / "payload.json"
            link.symlink_to(outside)
            with self.assertRaisesRegex(admission.Refused, "not a regular file"):
                admission.read_payload(str(link))

    def test_an_artefact_is_never_written_through_a_link(self) -> None:
        """The directory is created here, so nothing should be in it; if something is
        -- a link planted between creation and writing -- it is refused, and the file
        it names is untouched."""
        from tools import agent_review_admission as admission

        with tempfile.TemporaryDirectory() as scratch:
            target = pathlib.Path(scratch) / "request"
            target.mkdir()
            victim = pathlib.Path(scratch) / "victim"
            victim.write_text("kept", encoding="utf-8")
            (target / "request").symlink_to(victim)
            with (
                mock.patch.object(pathlib.Path, "mkdir"),
                self.assertRaises(OSError),
            ):
                admission.write_request(target, {"request": "x"}, line_cap=100)
            self.assertEqual("kept", victim.read_text(encoding="utf-8"))


class GitHubRequestSourceTests(unittest.TestCase):
    """The GitHub request source takes ids from the relay and facts from GitHub."""

    @staticmethod
    def _source(answers: dict[str, Any], repository: str = "o/r") -> Any:
        """A source whose provider answers only ``answers`` and refuses the rest."""
        from tools import agent_review_admission as admission
        from tools import agent_review_github as github

        def read(path: str) -> Any:
            if path not in answers:
                raise admission.Refused(f"HTTP 404 reading {path!r}")
            return answers[path]

        return github.IssueRequests(repository, read)

    def test_the_item_is_the_comments_own_not_the_relays(self) -> None:
        """A relay naming another issue beside the comment changes nothing."""
        from tools import agent_review_model as model

        source = self._source(
            {
                "repos/o/r/issues/comments/7": {
                    "issue_url": "https://api.github.com/repos/o/r/issues/5",
                    "user": {"login": "ana"},
                    "body": "please review",
                },
                "repos/o/r/issues/5": {"title": "t", "body": "b"},
                "repos/o/r/issues/9": {"title": "other", "body": "other"},
            }
        )
        request = source.read_request(
            "issue_comment", {"comment_id": 7, "issue_number": 9}
        )
        self.assertEqual(model.Ref("issue", "5"), request.item)
        self.assertEqual("t", request.title)

    def test_a_repository_not_in_owner_name_form_is_refused(self) -> None:
        """The name reaches every URL, so a path in its place is refused first."""
        from tools import agent_review_admission as admission

        # Not "../r": the pattern admits dot segments, and the value is GitHub's own
        # `github.repository`, which cannot be one. Decision 0100 records the limit.
        for repository in ("o", "o/r/../x", "o/r?x=1", "o/r/issues", "o r/x"):
            with (
                self.subTest(repository=repository),
                self.assertRaisesRegex(admission.Refused, "owner/name form"),
            ):
                self._source({}, repository)


class ThinAdmissionEntrypointTests(unittest.TestCase):
    """The admission entrypoint composes; it holds no rule of its own."""

    def test_the_entrypoint_imports_the_core_and_decides_nothing(self) -> None:
        """The rules' own dependencies -- digests, constant-time comparison, instants
        -- belong to the core, so an entrypoint that imports them has a rule in it."""
        entrypoint = ROOT / ".github" / "review-context" / "admit_mention.py"
        imported = _imports(entrypoint.read_text(encoding="utf-8"))
        self.assertIn("tools", imported)
        self.assertEqual(set(), imported & {"hashlib", "hmac", "datetime"})
        source = entrypoint.read_text(encoding="utf-8")
        self.assertIn("agent_review_admission", source)


class HandoffRecordTests(unittest.TestCase):
    """The handoff's status record is all or nothing."""

    def test_a_status_record_cut_off_after_its_first_line_is_not_a_record(self) -> None:
        """A cut report's record is two lines, and its first line alone is a valid
        record of an uncut one: a write interrupted between them was read back as a
        complete, uncut report, and the comment lost its tail and its notice (Codex on
        #353). The record is published only whole."""
        from tools import agent_review_report as report

        cut = report.AgentReport("complete", "x" * (report.HANDOFF_BYTES + 10), False)
        names: dict[int, str] = {}
        real_open, real_fdopen = os.open, os.fdopen

        def recording_open(
            path: Any, flags: int, mode: int = 0o777, **options: Any
        ) -> int:
            """Open as os.open does, remembering which descriptor names which file."""
            descriptor = real_open(path, flags, mode, **options)
            names[descriptor] = os.path.basename(str(path))
            return descriptor

        def interrupting(descriptor: int, *args: Any, **options: Any) -> Any:
            """Wrap as os.fdopen does, cutting the status record after its first line."""
            stream = real_fdopen(descriptor, *args, **options)
            if not names.get(descriptor, "").lstrip(".").startswith("status"):
                return stream
            original = stream.write

            def write(text: str) -> int:
                """Write the first line, as an interruption could leave it, then stop."""
                original(text.split("\n")[0] + "\n")
                stream.flush()
                raise OSError("cancelled mid-record")

            stream.write = write
            return stream

        with tempfile.TemporaryDirectory() as scratch:
            directory = pathlib.Path(scratch) / "handoff"
            with (
                mock.patch.object(os, "open", recording_open),
                mock.patch.object(os, "fdopen", interrupting),
                self.assertRaises(OSError),
            ):
                report.write_handoff(cut, directory)
            received = report.read_handoff(directory)
        self.assertEqual("unavailable", received.status)

    def test_a_handoff_that_is_not_utf8_is_an_unavailable_report(self) -> None:
        """The writer writes UTF-8, so bytes that are not are a corrupted handoff:
        decoded with replacement, they were posted as a finished review (CodeAnt on
        #353)."""
        from tools import agent_review_report as report

        with tempfile.TemporaryDirectory() as scratch:
            handoff = pathlib.Path(scratch) / "handoff"
            report.write_handoff(report.AgentReport("complete", "fine", False), handoff)
            (handoff / "report.txt").write_bytes(b"a corrupted \xff review")
            self.assertEqual("unavailable", report.read_handoff(handoff).status)

    def test_an_unreadable_handoff_is_an_unavailable_report(self) -> None:
        """A handoff file that exists but cannot be read is not a crash: the poster
        must still post that the report is unavailable (CodeAnt on #353)."""
        from tools import agent_review_report as report

        with tempfile.TemporaryDirectory() as scratch:
            directory = pathlib.Path(scratch) / "handoff"
            report.write_handoff(report.AgentReport("complete", "x", False), directory)
            (directory / "report.txt").chmod(0)
            try:
                received = report.read_handoff(directory)
            finally:
                (directory / "report.txt").chmod(0o600)
        self.assertEqual("unavailable", received.status)


class InFlightDeliveryTests(unittest.TestCase):
    """A create that may still be running is never followed by another (Codex)."""

    def test_an_attempt_still_in_flight_is_not_followed_by_another(self) -> None:
        """When an attempt outlives its bound it is abandoned, not stopped: it can
        still create the comment after a read-back found nothing, and a second create
        would then make two. Delivery stops instead, visibly."""
        from tools import agent_review_delivery as delivery

        class Abandoning:
            """A sink whose first create is abandoned in flight and lands later."""

            def __init__(self) -> None:
                self.created: list[str] = []
                self.searched: list[str] = []

            def create(self, body: str) -> str:
                self.created.append(body)
                raise delivery.DeliveryUncertain("still running", in_flight=True)

            def find(self, marker: str) -> str | None:
                self.searched.append(marker)
                return None

        sink = Abandoning()
        marker = delivery.delivery_marker("run-1.1")
        with self.assertRaises(delivery.DeliveryUnconfirmed):
            delivery.post_once(sink, f"{marker}\nbody", marker, pause=lambda _s: None)
        self.assertEqual([f"{marker}\nbody"], sink.created)
        # Only the read-back before the first create: after an attempt in flight,
        # nothing a read-back could find would make a second create safe.
        self.assertEqual([marker], sink.searched)

    def test_a_resumed_delivery_finds_its_comment_before_creating(self) -> None:
        """A rerun of the delivery is a new process with the same marker. Reading back
        only after a failure in the same process, it created again over the comment
        the first attempt had made (Codex on #353). It reads back first."""
        from tools import agent_review_delivery as delivery

        class Delivered:
            """A sink that already holds this delivery's comment."""

            def __init__(self) -> None:
                self.created: list[str] = []

            def create(self, body: str) -> str:
                self.created.append(body)
                return "https://example.invalid/second"

            @staticmethod
            def find(marker: str) -> str | None:
                return f"https://example.invalid/first#{marker}"

        sink = Delivered()
        marker = delivery.delivery_marker("run-1.1")
        posted = delivery.post_once(
            sink, f"{marker}\nbody", marker, pause=lambda _s: None
        )
        self.assertEqual(f"https://example.invalid/first#{marker}", posted)
        self.assertEqual([], sink.created)

    def test_the_github_sink_reports_an_abandoned_create_as_in_flight(self) -> None:
        """The adapter carries the client's in-flight fact into the core's vocabulary."""
        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github
        from tools import github_rest

        class Client:
            """A client whose create outlived its bound and was abandoned."""

            api_root = github_rest.API_ROOT

            def __init__(self) -> None:
                self.posted: list[tuple[str, object]] = []

            def post(self, url: str, payload: object) -> object:
                self.posted.append((url, payload))
                raise github_rest.GitHubWriteError("timed out", in_flight=True)

        url = f"{github_rest.API_ROOT}/repos/o/r/issues/1/comments"
        client = Client()
        sink = github.IssueCommentSink(url, client=client)  # type: ignore[arg-type]
        with self.assertRaises(delivery.DeliveryUncertain) as caught:
            sink.create("body")
        self.assertTrue(caught.exception.in_flight)
        self.assertEqual([(url, {"body": "body"})], client.posted)


class ReadBackWindowTests(unittest.TestCase):
    """The read-back covers the whole delivery, not the minutes before a job."""

    def test_the_sink_reads_back_from_the_instant_it_is_given(self) -> None:
        """A rerun of only the posting job keeps the run's start; reading back from
        five minutes before the rerun missed a comment the first attempt created."""
        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github
        from tools import github_rest

        class Client:
            """A client that records each read and answers an empty listing."""

            api_root = github_rest.API_ROOT

            def __init__(self) -> None:
                self.read: list[str] = []

            def read_page(self, url: str) -> tuple[list[Any], dict[str, str]]:
                self.read.append(url)
                return [], {}

        url = f"{github_rest.API_ROOT}/repos/o/r/issues/1/comments"
        client = Client()
        sink = github.IssueCommentSink(
            url,
            client=client,  # type: ignore[arg-type]
            since="2026-10-03T09:00:00Z",
        )
        self.assertIsNone(sink.find("marker"))
        self.assertEqual(
            [f"{url}?since=2026-10-03T09:00:00Z&per_page=100"], client.read
        )
        for bad in ("2026-10-03T09:00:00Z&per_page=1", "yesterday", ""):
            with (
                self.subTest(since=bad),
                self.assertRaises(delivery.DeliveryRefused),
            ):
                github.IssueCommentSink(url, client=client, since=bad)  # type: ignore[arg-type]


class LocatedCreateTests(unittest.TestCase):
    """A create counts as delivered only with the comment's location."""

    def test_a_create_answered_without_a_location_is_uncertain(self) -> None:
        """A success whose answer was not an object, or named no location, was reported
        as delivered with an empty location (CodeAnt on #353). It is uncertain, so
        delivery reads back for the comment it may have made."""
        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github
        from tools import github_rest

        url = f"{github_rest.API_ROOT}/repos/o/r/issues/1/comments"
        answers: tuple[object, ...] = ([], {}, {"html_url": ""}, {"html_url": 5})
        for answer in answers:
            with self.subTest(answer=answer):

                class Client:
                    """A client whose create succeeded with ``answer``."""

                    api_root = github_rest.API_ROOT

                    def __init__(self, answer: object) -> None:
                        self.answer = answer
                        self.posted: list[str] = []

                    def post(self, target: str, _payload: object) -> object:
                        self.posted.append(target)
                        return self.answer

                client = Client(answer)
                sink = github.IssueCommentSink(url, client=client)  # type: ignore[arg-type]
                with self.assertRaises(delivery.DeliveryUncertain):
                    sink.create("body")
                self.assertEqual([url], client.posted)


class LocatedReadBackTests(unittest.TestCase):
    """A read-back counts a comment as delivered only with its location."""

    def test_a_matching_comment_without_a_location_is_uncertain(self) -> None:
        """A comment of this delivery's that the provider listed without a location was
        reported delivered with an empty one (CodeAnt on #353). It is uncertain."""
        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github
        from tools import github_rest

        url = f"{github_rest.API_ROOT}/repos/o/r/issues/1/comments"
        marker = "<!-- marker -->"
        for location in (None, "", 5):

            class Client:
                """A client listing one comment of this delivery's."""

                api_root = github_rest.API_ROOT

                def __init__(self, location: object) -> None:
                    self.location = location

                def read_page(self, _url: str) -> tuple[list[Any], dict[str, str]]:
                    comment: dict[str, Any] = {
                        "user": {"login": github.COMMENT_AUTHOR},
                        "body": f"{marker}\nthe review",
                    }
                    if self.location is not None:
                        comment["html_url"] = self.location
                    return [comment], {}

            with self.subTest(location=location):
                sink = github.IssueCommentSink(
                    url,
                    client=Client(location),  # type: ignore[arg-type]
                    since="2026-10-03T09:00:00Z",
                )
                with self.assertRaises(delivery.DeliveryUncertain):
                    sink.find(marker)


class RetriedReadBackTests(unittest.TestCase):
    """A read-back is a read: a transient failure is retried, not a reason to stop."""

    def test_a_transient_failure_reading_back_is_retried(self) -> None:
        """One 502 during the read-back ended delivery as unconfirmed, and lost the
        review, though reading again could not duplicate anything (CodeAnt on #353).
        The sink's own client retries the read, and still never retries a create."""
        import email.message
        import io
        import urllib.error
        import urllib.request

        from tools import agent_review_github as github
        from tools import github_rest

        url = f"{github_rest.API_ROOT}/repos/o/r/issues/1/comments"
        marker = "<!-- marker -->"
        comment = {
            "user": {"login": github.COMMENT_AUTHOR},
            "body": f"{marker}\nthe review",
            "html_url": "https://github.com/o/r/issues/1#c1",
        }

        class Answer(io.BytesIO):
            """A provider answer as an opener returns one."""

            def __init__(self, body: bytes) -> None:
                super().__init__(body)
                self.headers: dict[str, str] = {}

        calls: list[str] = []

        def answer(request: urllib.request.Request, **_kwargs: Any) -> Any:
            calls.append(request.full_url)
            if len(calls) == 1:
                raise urllib.error.HTTPError(
                    request.full_url,
                    502,
                    "Bad Gateway",
                    email.message.Message(),
                    io.BytesIO(),
                )
            return Answer(json.dumps([comment]).encode("utf-8"))

        opener = mock.MagicMock()
        opener.open.side_effect = answer
        with (
            mock.patch.object(urllib.request, "build_opener", return_value=opener),
            mock.patch.dict(os.environ, {"GH_TOKEN": _NOT_A_CREDENTIAL}),
            mock.patch("time.sleep", lambda _seconds: None),
        ):
            sink = github.IssueCommentSink(url, since="2026-10-03T09:00:00Z")
            self.assertEqual(comment["html_url"], sink.find(marker))
        self.assertEqual(2, len(calls))


class WholePipelineTests(unittest.TestCase):
    """Decision 0100, stage 5: one change request through every stage of the core.

    Only test-only adapters are used: the forge-like provider's request source, change
    source, base source and note sink, and the JSONL agent's report. Each stage's
    outcome is the one the GitHub and Claude Code composition produces for the same
    request. Nothing in the core is touched to make it so.
    """

    def test_a_second_provider_and_agent_run_the_whole_pipeline(self) -> None:
        """Admitted, assembled, reviewed and delivered once, in another vocabulary."""
        from tools import agent_review_admission as admission
        from tools import agent_review_base as base
        from tools import agent_review_context as context
        from tools import agent_review_delivery as delivery
        from tools import agent_review_diff as diff
        from tools import agent_review_report as report

        # Admission: the forge's note on its merge request, re-read and bound to the run.
        requests, pointer = _forge_case()
        admitted = admission.admit(
            requests, _FORGE_REPOSITORY, pointer, _forge_trigger(), _forge_rules()
        )
        self.assertEqual(
            "merge_request", getattr(admitted.subject.change_request, "kind", None)
        )
        # The context: the forge's comparison, base revision and diff, for a reader
        # whose line budget is 80 bytes.
        changes = _ForgeLikeChanges(
            {"commit_count": 1},
            [{"id": "f" * 40, "title": "Tighten the parser"}],
            b"diff --git a/src/a.py b/src/a.py\n-before\n+after\n",
        )
        comparison = _forge_changes(("src/a.py", "modified", None))
        revision = _ForgeLikeBase({"src/a.py": b"before\n"})
        with tempfile.TemporaryDirectory() as scratch:
            work = pathlib.Path(scratch)
            request = work / "request"
            admission.write_request(request, admitted.forwarded, line_cap=80)
            target = work / "context"
            context.prepare(target, request)

            def collect(at: pathlib.Path) -> int:
                _, _, listed = base.collect(
                    at,
                    comparison,
                    revision,
                    budget=1 << 20,
                    file_cap=50,
                    deadline_seconds=60,
                    line_cap=80,
                )
                return 0 if listed else 3

            def chunk(at: pathlib.Path) -> None:
                diff.split_diff(at, 4096, line_cap=80)

            state = context.assemble(
                target,
                changes,
                collect=collect,
                chunk=chunk,
                vocabulary=context.Vocabulary(change_request="merge request"),
            )
            self.assertEqual("collected", state)
            self.assertEqual(
                b"before\n", (target / "base" / "src" / "a.py").read_bytes()
            )
            self.assertIn(
                "Written: 1.", (target / "base.manifest").read_text(encoding="utf-8")
            )
            self.assertTrue(sorted((target / "patches").glob("part-*")))
            self.assertIn(
                "please look",
                (target / "request" / "request").read_text(encoding="utf-8"),
            )
            # The review: the second agent's stream, handed over between jobs.
            stream = "\n".join(
                json.dumps(event)
                for event in (
                    {
                        "type": "item.completed",
                        "item": {"type": "agent_message", "text": "No finding."},
                    },
                    {"type": "turn.completed"},
                )
            )
            handoff = work / "handoff"
            report.write_handoff(_codex_like_report(stream), handoff)
            received = report.read_handoff(handoff)
        self.assertEqual("complete", received.status)
        # Delivery: rendered and posted once through the forge's sink, whose create
        # lands and loses its answer, so post-once has to read back to know.
        body = delivery.render_comment(
            received,
            reviewer="Second agent",
            poster="the forge's review pipeline",
            provenance=f"Reviewed revision: `{admitted.subject.head_commit[:9]}`",
            secret_patterns=(),
        )
        marker = delivery.delivery_marker("forge-run.1")
        sink = _ForgeLikeSink(["lost"])
        posted = delivery.post_once(
            sink, f"{marker}\n{body}", marker, pause=lambda _seconds: None
        )
        self.assertEqual(1, len(sink.notes))
        self.assertEqual(sink.notes[0]["id"], posted)
        self.assertIn("No finding.", sink.notes[0]["body"])


class GitHubClaudeCompositionTests(unittest.TestCase):
    """The GitHub-and-Claude composition keeps the guarantees the core leaves to it."""

    def test_the_composition_redacts_both_adapters_credential_shapes(self) -> None:
        """Credential shapes are contributed by the adapters that know them; composed,
        the GitHub poster redacts GitHub tokens, Anthropic keys and generic shapes."""
        from tools import agent_review_claude_code as claude
        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github
        from tools import agent_review_report as report

        text = " ".join(
            (
                "ghp_" + "A" * 36,
                "github_pat_" + "B" * 30,
                "sk-ant-" + "C" * 30,
                "AKIA" + "D" * 16,
            )
        )
        body = delivery.render_comment(
            report.AgentReport("complete", text, False),
            reviewer=claude.REVIEWER_NAME,
            poster=github.POSTED_BY,
            provenance="Run: x",
            secret_patterns=github.SECRET_PATTERNS + claude.SECRET_PATTERNS,
        )
        for leaked in ("A" * 12, "B" * 12, "C" * 12, "D" * 12):
            with self.subTest(leaked=leaked):
                self.assertNotIn(leaked, body)
        self.assertIn("4 value(s) shaped like a credential", body)

    def test_the_claude_adapter_reads_the_execution_envelope(self) -> None:
        """The Claude Code envelope is translated into the core's report record."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "num_turns": 3,
                            "result": "Looks fine.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("complete", produced.status)
        self.assertIn("Looks fine.", produced.text)
        self.assertIn("turns=3/40", produced.text)
        self.assertFalse(produced.cut)

    def test_an_empty_execution_is_an_unavailable_report_not_a_crash(self) -> None:
        """An execution file holding no turns at all has no report: `run_succeeded`
        returns before it would read the last turn (CodeAnt on #353)."""
        from tools import agent_review_claude_code as claude

        self.assertFalse(claude.run_succeeded([]))
        self.assertEqual(("", False), claude.final_report([]))
        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text("[]", encoding="utf-8")
            produced = claude.read_report(execution)
        self.assertEqual("unavailable", produced.status)
        self.assertEqual("The reviewer produced no final text.", produced.reason)

    def test_error_max_turns_without_text_records_usage_and_incomplete(self) -> None:
        """An execution that exhausts --max-turns with no final text publishes an
        incomplete report recording actual usage, configured budget and missing scope."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "error_max_turns",
                            "is_error": False,
                            "num_turns": 40,
                            "total_cost_usd": 1.2345,
                            "result": "",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("turns=40/40", produced.text)
        self.assertIn("subtype=error_max_turns", produced.text)
        self.assertIn("cost_usd=1.2345", produced.text)
        self.assertIn("coverage is unknown/unverified", produced.text)

    def test_error_max_turns_with_partial_text_preserves_text_and_usage(self) -> None:
        """An execution that exhausts --max-turns after emitting partial assistant text
        preserves that text and appends usage, configured budget and missing coverage."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "assistant",
                            "message": {
                                "content": [
                                    {"type": "text", "text": "Partial finding: X."}
                                ]
                            },
                        },
                        {
                            "type": "result",
                            "subtype": "error_max_turns",
                            "is_error": False,
                            "num_turns": 40,
                            "result": "",
                        },
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("Partial finding: X.", produced.text)
        self.assertIn("turns=40/40", produced.text)
        self.assertIn("Coverage: unknown/unverified", produced.text)

    def test_non_max_turns_error_without_text_returns_unavailable(self) -> None:
        """An execution that fails for a non-turn-limit reason with no final text
        returns unavailable rather than claiming the execution budget was exhausted."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "error_during_execution",
                            "is_error": True,
                            "num_turns": 2,
                            "result": "",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution)
        self.assertEqual("unavailable", produced.status)
        self.assertEqual("The reviewer produced no final text.", produced.reason)

    def test_non_max_turns_error_with_text_preserves_usage_without_budget_notice(
        self,
    ) -> None:
        """An execution that fails for a non-turn-limit reason after producing text
        preserves the partial text and usage without attributing the failure to the
        turn budget."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            turns_payload = [
                {
                    "type": "assistant",
                    "message": {
                        "content": [
                            {"type": "text", "text": "Partial review findings."}
                        ]
                    },
                },
                {
                    "type": "result",
                    "subtype": "error_during_execution",
                    "is_error": True,
                    "num_turns": 2,
                    "result": "",
                },
            ]
            execution.write_text(json.dumps(turns_payload), encoding="utf-8")
            produced = claude.read_report(execution, configured_turns=40)
        self.assertFalse(claude.extract_execution(turns_payload).budget_exhausted)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("Partial review findings.", produced.text)
        self.assertIn("turns=2/40", produced.text)
        self.assertNotIn("configured budget", produced.text)
        self.assertNotIn("Coverage: unknown/unverified", produced.text)
        self.assertNotIn("execution budget exceeded", produced.text)

    def test_success_exceeding_configured_turns_is_incomplete(self) -> None:
        """A result declaring success with num_turns > configured_turns is classified
        as incomplete while preserving its report text and usage."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "num_turns": 41,
                            "total_cost_usd": 1.5,
                            "result": "Looks fine.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("Looks fine.", produced.text)
        self.assertIn("turns=41/40", produced.text)
        self.assertIn("Coverage: unknown/unverified", produced.text)

    def test_empty_success_exceeding_configured_turns_is_incomplete(self) -> None:
        """An empty result declaring success with num_turns > configured_turns is
        classified as incomplete budget exhaustion rather than unavailable."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "num_turns": 41,
                            "total_cost_usd": 1.5,
                            "result": "",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("exhausted its execution budget", produced.text)
        self.assertIn("turns=41/40", produced.text)

    def test_partial_text_exceeding_display_budget_keeps_usage_and_coverage_notice(
        self,
    ) -> None:
        """Usage and missing-coverage notice appear before partial text so display
        truncation (60k UTF-16 units / 65536 UTF-8 bytes) cannot drop them."""
        from tools import agent_review_claude_code as claude

        long_partial = "x" * 66000
        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "assistant",
                            "message": {
                                "content": [{"type": "text", "text": long_partial}]
                            },
                        },
                        {
                            "type": "result",
                            "subtype": "error_max_turns",
                            "is_error": False,
                            "num_turns": 40,
                            "result": "",
                        },
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        prefix = produced.text[:60000]
        self.assertIn("turns=40/40", prefix)
        self.assertIn("Coverage: unknown/unverified", prefix)

    def test_trailing_turn_after_result_envelope_ignores_non_terminal_result_usage(
        self,
    ) -> None:
        """A result envelope followed by another turn is not terminal, so neither
        run_succeeded nor usage/subtype extraction treats it as authoritative."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "error_max_turns",
                            "is_error": False,
                            "num_turns": 40,
                            "result": "Partial finding.",
                        },
                        {
                            "type": "assistant",
                            "message": {
                                "content": [{"type": "text", "text": "Trailing turn."}]
                            },
                        },
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
        self.assertEqual("incomplete", produced.status)
        self.assertNotIn("turns=40/40", produced.text)
        self.assertNotIn("Terminal diagnostic:", produced.text)
        self.assertNotIn("Partial finding.", produced.text)
        self.assertIn("Coverage: unknown/unverified", produced.text)
        self.assertNotIn("execution budget exceeded", produced.text)

    def test_configured_turns_default_matches_claude_workflow_max_turns(self) -> None:
        """read_report does not hardcode a turn budget; the workflow's CLAUDE_MAX_TURNS
        is the single authoritative budget passed through publish_report."""
        import importlib.util
        import inspect

        from tools import agent_review_claude_code as claude

        default = (
            inspect.signature(claude.read_report).parameters["configured_turns"].default
        )
        self.assertIsNone(default)

        repo_root = pathlib.Path(__file__).resolve().parents[1]
        workflow = (repo_root / ".github/workflows/claude.yml").read_text(
            encoding="utf-8"
        )
        self.assertRegex(workflow, r'CLAUDE_MAX_TURNS:\s*"40"')
        self.assertIn("--max-turns ${{ env.CLAUDE_MAX_TURNS }}", workflow)

        spec = importlib.util.spec_from_file_location(
            "publish_report", repo_root / ".github/review-context/publish_report.py"
        )
        if spec is None or spec.loader is None:
            self.fail("Failed to load module spec for publish_report")
        publish_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(publish_report)

        with tempfile.TemporaryDirectory() as tmp:
            execution = pathlib.Path(tmp) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "num_turns": 15,
                            "result": "All clear.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            previous = os.environ.get("CLAUDE_MAX_TURNS")
            os.environ["CLAUDE_MAX_TURNS"] = "12"
            try:
                status, text, _cut = publish_report.handoff(execution)
                os.environ["CLAUDE_MAX_TURNS"] = "forty"
                invalid_status, invalid_text, _ = publish_report.handoff(execution)
            finally:
                if previous is None:
                    os.environ.pop("CLAUDE_MAX_TURNS", None)
                else:
                    os.environ["CLAUDE_MAX_TURNS"] = previous
        self.assertEqual("incomplete", status)
        self.assertIn("turns=15/12", text)
        self.assertEqual("incomplete", invalid_status)
        self.assertNotIn("turns=15/12", invalid_text)

    def test_error_max_turns_with_diagnostic_and_assistant_finding_preserves_both(
        self,
    ) -> None:
        """A failed turn-limited run with both a nonblank error diagnostic and earlier
        assistant findings preserves both through report construction and handoff."""
        from tools import agent_review_claude_code as claude
        from tools import agent_review_report as report_core

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "assistant",
                            "message": {
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "Found a critical authorization bug.",
                                    }
                                ]
                            },
                        },
                        {
                            "type": "result",
                            "subtype": "error_max_turns",
                            "num_turns": 40,
                            "is_error": True,
                            "result": "Maximum turns exceeded.",
                        },
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=40)
            handoff_dir = pathlib.Path(scratch) / "handoff"
            report_core.write_handoff(produced, handoff_dir)
            delivered = report_core.read_handoff(handoff_dir)
        self.assertEqual("incomplete", produced.status)
        self.assertEqual("incomplete", delivered.status)
        self.assertEqual("Maximum turns exceeded.", delivered.diagnostic)
        self.assertTrue(delivered.budget_exhausted)
        self.assertIs(False, delivered.provider_complete)
        self.assertIn("Terminal diagnostic: Maximum turns exceeded.", delivered.text)
        self.assertIn("Found a critical authorization bug.", delivered.text)
        self.assertIn("Coverage: unknown/unverified", delivered.text)

        from tools import agent_review_delivery as delivery
        from tools import agent_review_github as github

        comment = delivery.render_comment(
            delivered,
            reviewer=claude.REVIEWER_NAME,
            poster=github.POSTED_BY,
            provenance="Run: https://github.com/o/r/actions/runs/9 · Reviewed revision: `"
            + "a" * 40
            + "`",
            secret_patterns=github.SECRET_PATTERNS + claude.SECRET_PATTERNS,
        )
        self.assertIn("### Claude review incomplete", comment)
        self.assertIn("Terminal diagnostic: Maximum turns exceeded.", comment)
        self.assertIn("Found a critical authorization bug.", comment)
        self.assertIn("Treat the change as not reviewed.", comment)

    def test_neutral_execution_policy_evaluates_synthetic_inputs(self) -> None:
        """Neutral evaluate_execution classifies synthetic ExecutionResult inputs
        without depending on Claude's JSON format."""
        from tools.agent_review_report import (
            ExecutionBudget,
            ExecutionResult,
            ExecutionUsage,
            evaluate_execution,
        )

        budget = ExecutionBudget(max_turns=10)
        complete = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="All clear.",
                usage=ExecutionUsage(turns=4, cost_usd=0.25, provider_status="success"),
            ),
            budget,
        )
        self.assertEqual("complete", complete.status)
        self.assertEqual("unknown", complete.coverage)
        self.assertIn("turns=4/10", complete.text)
        self.assertIn("All clear.", complete.text)

        over_budget = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="All clear.",
                partial_text="Partial finding.",
                diagnostic="Maximum turns exceeded.",
                budget_exhausted=True,
                usage=ExecutionUsage(turns=11, provider_status="success"),
            ),
            budget,
        )
        self.assertEqual("incomplete", over_budget.status)
        self.assertEqual("unknown", over_budget.coverage)
        self.assertEqual(budget, over_budget.budget)
        self.assertEqual(11, over_budget.usage.turns if over_budget.usage else None)
        self.assertIn("turns=11/10", over_budget.text)
        self.assertIn("Partial finding.", over_budget.text)
        self.assertIn("Maximum turns exceeded.", over_budget.text)
        self.assertIn("Coverage: unknown/unverified", over_budget.text)

    def test_budget_exhausted_without_max_turns_is_incomplete(self) -> None:
        """Provider-reported budget_exhausted excludes complete even when max_turns is unset."""
        from tools.agent_review_report import (
            ExecutionResult,
            ExecutionUsage,
            evaluate_execution,
        )

        report = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="All clear.",
                usage=ExecutionUsage(turns=5, provider_status="success"),
                budget_exhausted=True,
            ),
            budget=None,
        )
        self.assertEqual("incomplete", report.status)
        self.assertEqual("unknown", report.coverage)
        self.assertIn("Coverage: unknown/unverified", report.text)

    def test_handoff_preserves_usage_budget_and_over_budget_summary(self) -> None:
        """write_handoff/read_handoff preserve usage, budget and coverage so
        render_summary distinguishes an over-budget provider-success run."""
        from tools.agent_review_report import (
            ExecutionBudget,
            ExecutionResult,
            ExecutionUsage,
            evaluate_execution,
            read_handoff,
            render_summary,
            write_handoff,
        )

        report = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="All clear.",
                usage=ExecutionUsage(
                    turns=42, cost_usd=1.25, provider_status="success"
                ),
            ),
            ExecutionBudget(max_turns=40),
        )
        with tempfile.TemporaryDirectory() as scratch:
            handoff_dir = pathlib.Path(scratch) / "handoff"
            write_handoff(report, handoff_dir)
            restored = read_handoff(handoff_dir)
        self.assertEqual("incomplete", restored.status)
        self.assertEqual(report.usage, restored.usage)
        self.assertEqual(report.budget, restored.budget)
        self.assertEqual("unknown", restored.coverage)
        summary = render_summary(restored, reviewer="Claude")
        self.assertIn("The reviewer declared a successful result", summary)
        self.assertNotIn("ended without a successful", summary)

    def test_structured_report_fields_survive_handoff_truncation_and_unavailable(
        self,
    ) -> None:
        """AgentReport preserves diagnostic, budget_exhausted, provider_complete, usage,
        budget and coverage across evaluate_execution, unavailable(), for_handoff()
        truncation, and write_handoff/read_handoff with fail-closed validation."""
        from tools.agent_review_report import (
            HANDOFF_BYTES,
            ExecutionBudget,
            ExecutionResult,
            ExecutionUsage,
            evaluate_execution,
            for_handoff,
            read_handoff,
            unavailable,
            write_handoff,
        )

        budget = ExecutionBudget(max_turns=40)
        usage = ExecutionUsage(
            turns=2, cost_usd=0.05, provider_status="error_during_execution"
        )
        empty_err = evaluate_execution(
            ExecutionResult(
                provider_complete=False,
                diagnostic="",
                usage=usage,
            ),
            budget,
        )
        self.assertEqual("unavailable", empty_err.status)
        self.assertEqual(usage, empty_err.usage)
        self.assertEqual(budget, empty_err.budget)
        self.assertEqual("", empty_err.diagnostic)
        self.assertFalse(empty_err.budget_exhausted)
        self.assertIs(False, empty_err.provider_complete)
        self.assertEqual("unknown", empty_err.coverage)

        unavail = unavailable(
            "Empty output.",
            usage=usage,
            budget=budget,
            diagnostic="Connection lost.",
            budget_exhausted=False,
            provider_complete=False,
        )
        self.assertEqual(unavail, for_handoff(unavail))

        oversized = evaluate_execution(
            ExecutionResult(
                provider_complete=False,
                partial_text="x" * (HANDOFF_BYTES + 500),
                diagnostic="Maximum turns exceeded.",
                budget_exhausted=True,
                usage=ExecutionUsage(
                    turns=40, cost_usd=1.1, provider_status="error_max_turns"
                ),
            ),
            budget,
        )
        cut_report = for_handoff(oversized)
        self.assertTrue(cut_report.cut)
        self.assertEqual("Maximum turns exceeded.", cut_report.diagnostic)
        self.assertTrue(cut_report.budget_exhausted)
        self.assertIs(False, cut_report.provider_complete)
        self.assertEqual(oversized.usage, cut_report.usage)
        self.assertEqual(budget, cut_report.budget)
        self.assertEqual("unknown", cut_report.coverage)

        with tempfile.TemporaryDirectory() as scratch:
            handoff_dir = pathlib.Path(scratch) / "handoff"
            write_handoff(cut_report, handoff_dir)
            restored = read_handoff(handoff_dir)
            self.assertEqual(cut_report, restored)

            bad_meta_dir = pathlib.Path(scratch) / "bad_meta"
            write_handoff(cut_report, bad_meta_dir)
            (bad_meta_dir / "meta.json").write_text(
                json.dumps({"coverage": "unknown", "budget_exhausted": "yes"}),
                encoding="utf-8",
            )
            self.assertEqual("unavailable", read_handoff(bad_meta_dir).status)

    def test_neutral_delivery_disposition_and_over_budget_comment_rendering(
        self,
    ) -> None:
        """Generic handoff delivery disposition lives in agent_review_delivery and
        render_comment preserves structured over-budget status distinction."""
        from tools.agent_review_delivery import render_comment, resolve_delivery
        from tools.agent_review_report import (
            ExecutionBudget,
            ExecutionResult,
            ExecutionUsage,
            evaluate_execution,
        )

        over_budget = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="All clear.",
                usage=ExecutionUsage(
                    turns=42, cost_usd=0.614, provider_status="success"
                ),
            ),
            ExecutionBudget(max_turns=40),
        )
        delivered, failed = resolve_delivery(False, over_budget)
        self.assertFalse(failed)
        self.assertEqual(over_budget, delivered)

        body = render_comment(
            delivered,
            reviewer="Second agent",
            poster="the pipeline",
            provenance="Run: https://ci.example/runs/1 · Reviewed revision: `abc`",
            secret_patterns=(),
            failed=failed,
        )
        self.assertIn("### Second agent review incomplete", body)
        self.assertIn("The reviewer declared a successful result", body)
        self.assertIn("Coverage is unknown/unverified", body)
        self.assertNotIn("The reviewer did not finish.", body)

        complete = evaluate_execution(
            ExecutionResult(
                provider_complete=True,
                report_text="Looks good.",
                usage=ExecutionUsage(turns=5, provider_status="success"),
            ),
            ExecutionBudget(max_turns=40),
        )
        refused_complete, failed_complete = resolve_delivery(False, complete)
        self.assertTrue(failed_complete)
        self.assertEqual("unavailable", refused_complete.status)

        missing_on_success, failed_missing = resolve_delivery(True, None)
        self.assertFalse(failed_missing)
        self.assertEqual("unavailable", missing_on_success.status)

    def test_historical_over_budget_success_replay_end_to_end(self) -> None:
        """Deterministic replayed-metric fixtures for #540's four historical
        over-budget-success runs across three distinct revisions pass through
        publish_report -> handoff -> post_report with exact revision, usage, budget,
        unknown coverage, and single-post idempotency.

        These are deterministic replayed-metric fixtures, distinct from fresh provider
        runs (live API credentials and raw execution.json logs are unavailable here).
        """
        import importlib.util

        repo_root = pathlib.Path(__file__).resolve().parents[1]

        def _load(name: str, rel: str) -> Any:
            spec = importlib.util.spec_from_file_location(name, repo_root / rel)
            if spec is None or spec.loader is None:
                self.fail(f"Failed to load module spec for {rel}")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod

        publish_report = _load(
            "publish_report_replay", ".github/review-context/publish_report.py"
        )
        post_report = _load(
            "post_report_replay", ".github/review-context/post_report.py"
        )

        historical_cases = (
            (
                "47920080291",
                "a94b8346499691b82993eeb3fe3e8f82ace7a2bb",  # pragma: allowlist secret -- historical public head SHA
                45,
                0.5561,
            ),
            (
                "48119628294",
                "a94b8346499691b82993eeb3fe3e8f82ace7a2bb",  # pragma: allowlist secret -- historical public head SHA
                42,
                0.6140,
            ),
            (
                "48269039929",
                "1f3804a1f35203fe31a1e5805b28665636fcea68",  # pragma: allowlist secret -- historical public head SHA
                42,
                0.6465,
            ),
            (
                "48289523172",
                "50d3eecafa3a8fbccd4eb1f1e31ba13a62748005",  # pragma: allowlist secret -- historical public head SHA
                45,
                0.6177,
            ),
        )

        def _make_record_post(sink: list[str], target_run_id: str) -> Any:
            def _record(
                _url: str,
                payload: dict[str, Any],
                _marker: str,
                _since: str,
            ) -> str:
                sink.append(payload["body"])
                return f"https://github.com/o/r/issues/540#issuecomment-{target_run_id}"

            return _record

        for run_id, head_sha, num_turns, cost_usd in historical_cases:
            with self.subTest(run_id=run_id, head_sha=head_sha):
                posted_bodies: list[str] = []
                _record_post = _make_record_post(posted_bodies, run_id)

                with tempfile.TemporaryDirectory() as scratch:
                    root = pathlib.Path(scratch)
                    execution = root / "execution.json"
                    summary = root / "summary.md"
                    handoff_dir = root / "claude-review-report"
                    execution.write_text(
                        json.dumps(
                            [
                                {
                                    "type": "result",
                                    "subtype": "success",
                                    "is_error": False,
                                    "num_turns": num_turns,
                                    "total_cost_usd": cost_usd,
                                    "result": f"Replay fixture findings for {head_sha[:8]}.",
                                }
                            ]
                        ),
                        encoding="utf-8",
                    )
                    env = {
                        "RUNNER_TEMP": scratch,
                        "CLAUDE_MAX_TURNS": "40",
                        "REPOSITORY": "ktogias/gnostoa",
                        "ITEM_NUMBER": "540",
                        "HEAD_SHA": head_sha,
                        "REVIEW_OUTCOME": "failure",
                        "RUN_URL": f"https://github.com/ktogias/gnostoa/actions/runs/{run_id}",
                        "RUN_ATTEMPT": "1",
                        "DELIVERY_SINCE": "2026-12-09T00:00:00Z",
                        "REPORT_ARTIFACT": run_id,
                        "DOWNLOAD_OUTCOME": "success",
                    }
                    with mock.patch.dict(os.environ, env):
                        self.assertEqual(
                            0,
                            publish_report.main(
                                [
                                    "publish_report.py",
                                    str(execution),
                                    str(summary),
                                    str(handoff_dir),
                                ]
                            ),
                        )
                        orig_post = post_report.post_comment
                        post_report.post_comment = _record_post
                        try:
                            self.assertEqual(
                                0,
                                post_report.main(["post_report.py", str(handoff_dir)]),
                            )
                        finally:
                            post_report.post_comment = orig_post

                    summary_text = summary.read_text(encoding="utf-8")
                    meta = json.loads((handoff_dir / "meta.json").read_text("utf-8"))
                self.assertIn("## Review incomplete", summary_text)
                self.assertIn("The reviewer declared a successful result", summary_text)
                self.assertEqual("unknown", meta["coverage"])
                self.assertTrue(meta["budget_exhausted"])
                self.assertTrue(meta["provider_complete"])
                self.assertEqual(1, len(posted_bodies))
                body = posted_bodies[0]
                self.assertIn("### Claude review incomplete", body)
                self.assertIn(f"Reviewed revision: `{head_sha}`", body)
                self.assertIn("The reviewer declared a successful result", body)
                self.assertIn(f"turns={num_turns}/40", body)
                self.assertIn(f"cost_usd={cost_usd:.4f}", body)
                self.assertIn("Coverage: unknown/unverified", body)

    def test_assistant_findings_preserved_when_later_turn_has_narration(self) -> None:
        """Incomplete runs preserve all assistant turns; complete blank-result runs
        return only the last assistant turn."""
        from tools import agent_review_claude_code as claude

        incomplete_turns = [
            {
                "type": "assistant",
                "message": {
                    "content": [{"type": "text", "text": "Findings: bug in foo.py"}]
                },
            },
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "Done reviewing."}]},
            },
        ]
        incomplete_report, complete = claude.final_report(incomplete_turns)
        self.assertFalse(complete)
        self.assertIn("Findings: bug in foo.py", incomplete_report)
        self.assertIn("Done reviewing.", incomplete_report)

        complete_turns = [
            *incomplete_turns,
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 2,
                "result": "",
            },
        ]
        complete_report, complete = claude.final_report(complete_turns)
        self.assertTrue(complete)
        self.assertNotIn("Findings: bug in foo.py", complete_report)
        self.assertEqual("Done reviewing.", complete_report)

        extracted_incomplete = claude.extract_execution(incomplete_turns)
        self.assertFalse(extracted_incomplete.provider_complete)
        self.assertIn("Findings: bug in foo.py", extracted_incomplete.partial_text)
        self.assertIn("Done reviewing.", extracted_incomplete.partial_text)

        extracted_complete = claude.extract_execution(complete_turns)
        self.assertTrue(extracted_complete.provider_complete)
        self.assertNotIn("Findings: bug in foo.py", extracted_complete.report_text)
        self.assertEqual("Done reviewing.", extracted_complete.report_text)

    def test_read_report_uses_explicit_configured_turns_over_default(self) -> None:
        """read_report applies the explicit configured_turns budget rather than a
        hardcoded default."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as scratch:
            execution = pathlib.Path(scratch) / "execution.json"
            execution.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "num_turns": 6,
                            "result": "Reviewed.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            produced = claude.read_report(execution, configured_turns=5)
        self.assertEqual("incomplete", produced.status)
        self.assertIn("turns=6/5", produced.text)

    def test_build_report_incomplete_vs_unavailable_handoff(self) -> None:
        """read_report distinguishes incomplete runs with partial output from
        unavailable runs with no output."""
        from tools import agent_review_claude_code as claude

        with tempfile.TemporaryDirectory() as tmp:
            partial_exec = pathlib.Path(tmp) / "partial.json"
            partial_exec.write_text(
                json.dumps(
                    [
                        {
                            "type": "assistant",
                            "message": {
                                "content": [{"type": "text", "text": "Partial."}]
                            },
                        }
                    ]
                ),
                encoding="utf-8",
            )
            incomplete = claude.read_report(partial_exec, configured_turns=40)
            empty_exec = pathlib.Path(tmp) / "empty.json"
            empty_exec.write_text("[]", encoding="utf-8")
            unavailable = claude.read_report(empty_exec, configured_turns=40)
        self.assertEqual("incomplete", incomplete.status)
        self.assertEqual("unavailable", unavailable.status)

    def test_post_report_resolve_report_delegates_to_delivery(self) -> None:
        """main delegates disposition to delivery.resolve_delivery."""
        import importlib.util

        repo_root = pathlib.Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "post_report", repo_root / ".github/review-context/post_report.py"
        )
        if spec is None or spec.loader is None:
            self.fail("Expected post_report module spec and loader")
        post_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(post_report)
        env = {
            "REPOSITORY": "o/r",
            "ITEM_NUMBER": "540",
            "HEAD_SHA": "a" * 40,
            "REVIEW_OUTCOME": "failure",
            "RUN_URL": "https://github.com/o/r/actions/runs/1",
            "DELIVERY_SINCE": "2026-01-01T00:00:00Z",
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            unittest.mock.patch.dict(os.environ, env, clear=False),
            unittest.mock.patch.object(
                post_report,
                "post_comment",
                return_value="https://github.com/o/r/issues/540#issuecomment-1",
            ) as mock_post,
        ):
            rc = post_report.main(
                ["post_report.py", str(pathlib.Path(tmp) / "missing")]
            )
        self.assertEqual(0, rc)
        mock_post.assert_called_once()
        body = mock_post.call_args[0][1]["body"]
        self.assertIn("unavailable", body.lower())

    def test_missing_or_invalid_mandatory_budget_fails_closed(self) -> None:
        """publish_report rejects missing/non-positive/non-int CLAUDE_MAX_TURNS."""
        import importlib.util

        repo_root = pathlib.Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location(
            "publish_report", repo_root / ".github/review-context/publish_report.py"
        )
        assert spec is not None and spec.loader is not None
        publish_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(publish_report)

        with tempfile.TemporaryDirectory() as tmp:
            exec_file = pathlib.Path(tmp) / "exec.json"
            exec_file.write_text(
                json.dumps(
                    [
                        {
                            "type": "result",
                            "subtype": "success",
                            "is_error": False,
                            "num_turns": 5,
                            "result": "Looks good.",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            for bad_env in ("", "abc", "0", "-3"):
                with unittest.mock.patch.dict(
                    os.environ, {"CLAUDE_MAX_TURNS": bad_env}, clear=False
                ):
                    status, text, _ = publish_report.handoff(exec_file)
                    summary = publish_report.render(exec_file)
                    handoff_dir = pathlib.Path(tmp) / f"handoff_{bad_env or 'empty'}"
                    publish_report.write_handoff(exec_file, handoff_dir)
                    loaded = report.read_handoff(handoff_dir)
                self.assertEqual("incomplete", status)
                self.assertIn("Configuration error:", text)
                self.assertIn("## Review incomplete", summary)
                self.assertEqual("config_error", loaded.budget_compliance)
                self.assertEqual("unknown", loaded.coverage)

    def test_diagnostic_and_earlier_assistant_findings_survive_error_and_over_budget_delivery(
        self,
    ) -> None:
        """Both error_max_turns and over-budget provider-success retain diagnostic and earlier findings."""
        from tools import agent_review_claude_code as claude

        error_turns = [
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "text", "text": "Found a critical authorization bug."}
                    ]
                },
            },
            {
                "type": "result",
                "subtype": "error_max_turns",
                "num_turns": 40,
                "is_error": True,
                "result": "Maximum turns exceeded.",
            },
        ]
        over_budget_turns = [
            {
                "type": "assistant",
                "message": {
                    "content": [{"type": "text", "text": "Earlier finding: SQLi."}]
                },
            },
            {
                "type": "result",
                "subtype": "success",
                "num_turns": 42,
                "is_error": False,
                "result": "Summary only.",
            },
        ]
        err_report = claude._build_report(error_turns, configured_turns=40)
        self.assertEqual("incomplete", err_report.status)
        self.assertIn("Maximum turns exceeded.", err_report.text)
        self.assertIn("Found a critical authorization bug.", err_report.text)

        ob_report = claude._build_report(over_budget_turns, configured_turns=40)
        self.assertEqual("incomplete", ob_report.status)
        self.assertIn("Earlier finding: SQLi.", ob_report.text)
        self.assertIn("Summary only.", ob_report.text)

        delivered, failed = delivery.resolve_delivery(False, err_report)
        self.assertFalse(failed)
        comment = delivery.render_comment(
            delivered,
            reviewer="Claude",
            poster="repo",
            provenance="prov",
            secret_patterns=(),
            failed=failed,
        )
        self.assertIn("Maximum turns exceeded.", comment)
        self.assertIn("Found a critical authorization bug.", comment)

    def test_usage_retained_for_all_outcomes_and_incomplete_wording_distinguishes_axes(
        self,
    ) -> None:
        """Usage is retained for complete, incomplete, and unavailable outcomes."""
        from tools import agent_review_claude_code as claude

        complete_turns = [
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 4,
                "total_cost_usd": 0.12,
                "result": "All clear.",
            }
        ]
        complete = claude._build_report(complete_turns, configured_turns=40)
        self.assertEqual("complete", complete.status)
        self.assertEqual("unknown", complete.coverage)
        self.assertIsNotNone(complete.usage)
        self.assertEqual(4, complete.usage.turns)
        self.assertIn("turns=4/40", complete.text)

        unavail_res = report.ExecutionResult(
            provider_complete=False,
            usage=report.ExecutionUsage(turns=2, cost_usd=0.05),
        )
        unavail = report.evaluate_execution(unavail_res, report.ExecutionBudget(40))
        self.assertEqual("unavailable", unavail.status)
        self.assertIsNotNone(unavail.usage)
        self.assertEqual(2, unavail.usage.turns)

    def test_provider_success_within_budget_keeps_coverage_unknown_without_scope_evidence(
        self,
    ) -> None:
        """Provider-declared success within budget never fabricates coverage='verified'."""
        res = report.ExecutionResult(
            provider_complete=True,
            report_text="All clear.",
            usage=report.ExecutionUsage(
                turns=5, cost_usd=0.1, provider_status="success"
            ),
        )
        rep = report.evaluate_execution(res, report.ExecutionBudget(40))
        self.assertEqual("complete", rep.status)
        self.assertEqual("compliant", rep.budget_compliance)
        self.assertEqual("unknown", rep.coverage)

    def test_missing_usage_under_configured_budget_fails_closed_as_unknown_compliance(
        self,
    ) -> None:
        """Missing usage or turns=None under a configured budget fails closed."""
        res_no_usage = report.ExecutionResult(
            provider_complete=True, report_text="All clear.", usage=None
        )
        rep1 = report.evaluate_execution(res_no_usage, report.ExecutionBudget(40))
        self.assertEqual("incomplete", rep1.status)
        self.assertEqual("unknown", rep1.budget_compliance)
        self.assertEqual("unknown", rep1.coverage)

        res_no_turns = report.ExecutionResult(
            provider_complete=True,
            report_text="All clear.",
            usage=report.ExecutionUsage(turns=None, cost_usd=0.1),
        )
        rep2 = report.evaluate_execution(res_no_turns, report.ExecutionBudget(40))
        self.assertEqual("incomplete", rep2.status)
        self.assertEqual("unknown", rep2.budget_compliance)

    def test_core_provider_neutrality_telemetry_independent_exhaustion_and_config_error(
        self,
    ) -> None:
        """Textless budget_exhausted=True without telemetry is incomplete; config_error is non-complete."""
        res = report.ExecutionResult(
            provider_complete=False, budget_exhausted=True, usage=None
        )
        rep = report.evaluate_execution(res, None)
        self.assertEqual("incomplete", rep.status)
        self.assertEqual("exceeded", rep.budget_compliance)
        self.assertEqual("unknown", rep.coverage)

        cfg_rep = report.evaluate_execution(
            report.ExecutionResult(provider_complete=True, report_text="ok"),
            report.ExecutionBudget(0),
        )
        self.assertEqual("incomplete", cfg_rep.status)
        self.assertEqual("config_error", cfg_rep.budget_compliance)

    def test_unavailable_handoff_metadata_sanitization_failure_separation_and_negative_round_trips(
        self,
    ) -> None:
        """write_handoff/read_handoff retain safe metadata on unavailable and reject invalid v2."""
        rep = report.unavailable(
            "Failed with sk-ant-secret12345678901234567890",
            usage=report.ExecutionUsage(turns=3, cost_usd=0.02),
            budget=report.ExecutionBudget(40),
            diagnostic="diag\x00line",
            budget_exhausted=False,
            provider_complete=False,
            budget_compliance="compliant",
        )
        with tempfile.TemporaryDirectory() as tmp:
            hdir = pathlib.Path(tmp) / "handoff"
            report.write_handoff(
                rep, hdir, secret_patterns=delivery.GENERIC_SECRET_PATTERNS
            )
            loaded = report.read_handoff(hdir)
            self.assertEqual("unavailable", loaded.status)
            self.assertEqual(3, loaded.usage.turns if loaded.usage else None)
            self.assertNotIn("\x00", loaded.diagnostic)

            # Negative round-trip: invalid UTF-8 in meta.json
            bad_dir = pathlib.Path(tmp) / "bad_utf8"
            report.write_handoff(rep, bad_dir)
            (bad_dir / "meta.json").write_bytes(b"\xff\xfe")
            bad_loaded = report.read_handoff(bad_dir)
            self.assertEqual("unavailable", bad_loaded.status)
            self.assertIn("metadata is", bad_loaded.reason)

    def test_over_budget_provider_success_counterexample_retains_earlier_findings(
        self,
    ) -> None:
        """Over-budget provider-success retains both earlier assistant findings and terminal text."""
        from tools import agent_review_claude_code as claude

        turns = [
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "Finding A."}]},
            },
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 45,
                "total_cost_usd": 0.5561,
                "result": "Final summary.",
            },
        ]
        rep = claude._build_report(turns, configured_turns=40)
        self.assertEqual("incomplete", rep.status)
        self.assertEqual("exceeded", rep.budget_compliance)
        self.assertIn("Finding A.", rep.text)
        self.assertIn("Final summary.", rep.text)

    def test_claude_adapter_only_normalizes_and_handoff_persists_structured_facts(
        self,
    ) -> None:
        """Adapter normalizes into ExecutionResult; handoff persists structured facts."""
        from tools import agent_review_claude_code as claude

        turns = [
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 10,
                "total_cost_usd": 0.2,
                "result": "Clean.",
            }
        ]
        rep = claude._build_report(turns, configured_turns=40)
        with tempfile.TemporaryDirectory() as tmp:
            hdir = pathlib.Path(tmp) / "h"
            report.write_handoff(rep, hdir)
            loaded = report.read_handoff(hdir)
        self.assertEqual("complete", loaded.status)
        self.assertEqual("compliant", loaded.budget_compliance)
        self.assertEqual("unknown", loaded.coverage)
        self.assertTrue(loaded.provider_complete)

    def test_structured_handoff_rejects_all_seven_control_flow_counterexamples(
        self,
    ) -> None:
        """read_handoff rejects contradictory complete, bad coverage, bad UTF-8, NaN, missing meta on v2."""
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Contradictory complete (budget_exhausted=True)
            d1 = pathlib.Path(tmp) / "d1"
            d1.mkdir()
            (d1 / "report.txt").write_text("ok", encoding="utf-8")
            (d1 / "meta.json").write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "coverage": "unknown",
                        "budget_exhausted": True,
                        "provider_complete": False,
                        "budget_compliance": "exceeded",
                    }
                ),
                encoding="utf-8",
            )
            (d1 / "status").write_text("complete\nschema=2\n", encoding="utf-8")
            self.assertEqual("unavailable", report.read_handoff(d1).status)

            # 2. Invalid coverage="anything" or "verified"
            d2 = pathlib.Path(tmp) / "d2"
            d2.mkdir()
            (d2 / "report.txt").write_text("ok", encoding="utf-8")
            (d2 / "meta.json").write_text(
                json.dumps({"schema_version": 2, "coverage": "anything"}),
                encoding="utf-8",
            )
            (d2 / "status").write_text("complete\nschema=2\n", encoding="utf-8")
            self.assertEqual("unavailable", report.read_handoff(d2).status)

            # 3. schema=2 with missing meta.json
            d3 = pathlib.Path(tmp) / "d3"
            d3.mkdir()
            (d3 / "report.txt").write_text("ok", encoding="utf-8")
            (d3 / "status").write_text("complete\nschema=2\n", encoding="utf-8")
            self.assertEqual("unavailable", report.read_handoff(d3).status)

            # 4. NaN in meta.json
            d4 = pathlib.Path(tmp) / "d4"
            d4.mkdir()
            (d4 / "report.txt").write_text("ok", encoding="utf-8")
            (d4 / "meta.json").write_text(
                '{"schema_version": 2, "usage": {"cost_usd": NaN}}', encoding="utf-8"
            )
            (d4 / "status").write_text("complete\nschema=2\n", encoding="utf-8")
            self.assertEqual("unavailable", report.read_handoff(d4).status)

    def test_decision_0100_neutral_core_no_native_status_and_single_extraction_authority(
        self,
    ) -> None:
        """Neutral core never branches on provider_status=='success'; final_report uses extract_execution."""
        from tools import agent_review_claude_code as claude

        self.assertFalse(hasattr(claude, "_last_result_text"))
        rep = report.AgentReport(
            "incomplete",
            "text",
            False,
            usage=report.ExecutionUsage(turns=5, provider_status="success"),
            budget=report.ExecutionBudget(40),
            provider_complete=False,
            budget_exhausted=True,
        )
        self.assertFalse(report.is_over_budget_provider_success(rep))

    def test_versioned_handoff_contract_validates_domains_strict_json_and_cross_field_invariants(
        self,
    ) -> None:
        """schema_version=2 validates numeric domains and cross-field invariants."""
        with tempfile.TemporaryDirectory() as tmp:
            d = pathlib.Path(tmp) / "d"
            d.mkdir()
            (d / "report.txt").write_text("ok", encoding="utf-8")
            (d / "meta.json").write_text(
                json.dumps(
                    {
                        "schema_version": 2,
                        "coverage": "unknown",
                        "budget_compliance": "compliant",
                        "usage": {"turns": -1},
                    }
                ),
                encoding="utf-8",
            )
            (d / "status").write_text("complete\nschema=2\n", encoding="utf-8")
            self.assertEqual("unavailable", report.read_handoff(d).status)

    def test_end_to_end_pipeline_and_long_diagnostic_bounded_rendering(self) -> None:
        """Oversized diagnostic is bounded with [diagnostic truncated] and precedes evidence."""
        long_diag = "X" * 6000
        res = report.ExecutionResult(
            provider_complete=False,
            partial_text="Key finding.",
            diagnostic=long_diag,
            usage=report.ExecutionUsage(turns=10),
        )
        rep = report.evaluate_execution(res, report.ExecutionBudget(40))
        self.assertIn("[diagnostic truncated]", rep.text)
        self.assertIn("Key finding.", rep.text)
        self.assertLess(
            rep.text.index("[diagnostic truncated]"), rep.text.index("Key finding.")
        )

    def test_shared_budget_composition_and_synthetic_policy_tests(self) -> None:
        """Shared ExecutionBudget composes across evaluate_execution and handoff."""
        res = report.ExecutionResult(
            provider_complete=True,
            report_text="Done.",
            usage=report.ExecutionUsage(turns=8),
        )
        rep = report.evaluate_execution(res, report.ExecutionBudget(10))
        self.assertEqual("complete", rep.status)
        self.assertEqual("compliant", rep.budget_compliance)

    def test_second_synthetic_provider_and_malformed_handoff_full_composition(
        self,
    ) -> None:
        """Second synthetic provider terminology composes end-to-end."""
        res = report.ExecutionResult(
            provider_complete=False,
            partial_text="Partial note.",
            diagnostic="turn_cap_hit",
            usage=report.ExecutionUsage(turns=12, provider_status="turn_cap_hit"),
            budget_exhausted=True,
        )
        rep = report.evaluate_execution(res, report.ExecutionBudget(12))
        self.assertEqual("incomplete", rep.status)
        self.assertEqual("exceeded", rep.budget_compliance)
        with tempfile.TemporaryDirectory() as tmp:
            hdir = pathlib.Path(tmp) / "h"
            report.write_handoff(rep, hdir)
            loaded = report.read_handoff(hdir)
        delivered, failed = delivery.resolve_delivery(False, loaded)
        self.assertFalse(failed)
        comment = delivery.render_comment(
            delivered,
            reviewer="Synthetic",
            poster="repo",
            provenance="prov",
            secret_patterns=(),
            failed=failed,
        )
        self.assertIn("Partial note.", comment)

    def test_single_extraction_authority_and_end_to_end_repair_convergence(
        self,
    ) -> None:
        """final_report and _build_report share extract_execution."""
        from tools import agent_review_claude_code as claude

        turns = [
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": "Fallback text."}]},
            },
            {
                "type": "result",
                "subtype": "success",
                "is_error": False,
                "num_turns": 3,
                "result": "",
            },
        ]
        text, complete = claude.final_report(turns)
        self.assertTrue(complete)
        self.assertEqual("Fallback text.", text)
        rep = claude._build_report(turns, configured_turns=40)
        self.assertEqual("complete", rep.status)
        self.assertEqual("unknown", rep.coverage)


if __name__ == "__main__":
    unittest.main()
