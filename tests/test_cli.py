"""
Tests for the ``asimov gw`` command group (``datafind.cli``).

These point ``AsimovDataRepository`` at a small local fixture directory via
``ASIMOV_DATA_PATH`` instead of the real ``asimov/data`` clone, so the tests
run offline and don't depend on what's checked out on the machine running
them.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock

import yaml
from click.testing import CliRunner

from datafind.cli import gw
from datafind.repository import get_repository


def _write(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(textwrap.dedent(content))


def _build_fixture_repo(root):
    """Lay out a minimal asimov-data-shaped tree under ``root``."""
    _write(
        os.path.join(root, "events", "gwtc-2-1", "GW150914_095045.yaml"),
        """
        kind: event
        name: GW150914_095045
        event time: 1126259462.4
        interferometers: [H1, L1]
        """,
    )
    _write(
        os.path.join(root, "analyses", "production-default.yaml"),
        """
        kind: analysis
        name: production-default
        pipeline: bilby
        """,
    )
    _write(
        os.path.join(root, "defaults", "production-pe.yaml"),
        yaml.safe_dump({"kind": "configuration", "name": "production-pe"}),
    )
    _write(
        os.path.join(root, "defaults", "production-pe-priors.yaml"),
        yaml.safe_dump({"kind": "configuration", "name": "production-pe-priors"}),
    )


class GwCliFixtureTests(unittest.TestCase):
    """Tests that exercise the CLI against a hermetic fixture repository."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        _build_fixture_repo(self.tmpdir)

        # AsimovDataRepository is a module-level singleton, and it reads
        # ASIMOV_DATA_PATH fresh on every call, so pointing the env var at
        # the fixture is enough to isolate each test - no need to touch the
        # singleton itself.
        env_patch = unittest.mock.patch.dict(os.environ, {"ASIMOV_DATA_PATH": self.tmpdir})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_events_list_shows_fixture_event(self):
        result = CliRunner().invoke(gw, ["events", "list"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("GW150914_095045", result.output)

    def test_analyses_list_shows_fixture_analysis(self):
        result = CliRunner().invoke(gw, ["analyses", "list"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("production-default", result.output)

    def test_setup_dry_run_plans_expected_steps(self):
        result = CliRunner().invoke(
            gw,
            [
                "setup",
                "--name",
                "test-project",
                "--events",
                "GW150914_095045",
                "--dry-run",
            ],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("GW150914_095045", result.output)
        self.assertIn("DRY RUN", result.output)
        self.assertIn("production-default", result.output)

    def test_repository_get_event_roundtrip(self):
        repo = get_repository()
        event = repo.get_event("GW150914_095045")
        self.assertIsNotNone(event)
        self.assertEqual(event["catalog"], "gwtc-2-1")


def _ledger_productions(project_dir):
    """
    Read ``{event: [(analysis, pipeline), ...]}`` from a project's ledger.

    Done in a subprocess because asimov reads its project configuration from
    the current directory when it is first imported.
    """
    script = (
        "import json\n"
        "from asimov import current_ledger as ledger\n"
        "print(json.dumps({e.name: [[p.name, str(p.pipeline)] for p in e.productions]"
        " for e in ledger.get_event()}))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project_dir, capture_output=True, text=True, check=True,
    )
    import json
    return {k: [tuple(p) for p in v] for k, v in json.loads(result.stdout.splitlines()[-1]).items()}


@unittest.skipIf(shutil.which("asimov") is None, "the asimov command is not on PATH")
class GwCliRealProjectTests(unittest.TestCase):
    """
    Run ``setup`` and ``events add`` for real (not ``--dry-run``), so the
    ``asimov`` commands they generate are actually executed against a new
    project.
    """

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        self.data = os.path.join(self.tmpdir, "asimov-data")
        _build_fixture_repo(self.data)
        _write(
            os.path.join(self.data, "events", "gwtc-2-1", "GW151226_033853.yaml"),
            """
            kind: event
            name: GW151226_033853
            event time: 1135136350.6
            interferometers: [H1, L1]
            """,
        )
        _write(
            os.path.join(self.data, "analyses", "get-data.yaml"),
            """
            kind: analysis
            name: get-data
            pipeline: gwdata
            download: [calibration]
            source:
              type: public
            """,
        )
        self.work = os.path.join(self.tmpdir, "work")
        os.makedirs(self.work)

        env_patch = unittest.mock.patch.dict(os.environ, {"ASIMOV_DATA_PATH": self.data})
        env_patch.start()
        self.addCleanup(env_patch.stop)

        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)

    def _setup_project(self):
        result = CliRunner().invoke(
            gw,
            [
                "setup",
                "--name", "real-project",
                "--events", "GW150914_095045",
                "--analyses", "get-data",
                "--directory", self.work,
            ],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        return os.path.join(self.work, "real-project")

    def test_setup_creates_project_with_event_and_analysis(self):
        project = self._setup_project()
        self.assertTrue(os.path.isfile(os.path.join(project, ".asimov", "asimov.conf")))
        # asimov init must not have scattered the project into --directory itself.
        self.assertFalse(os.path.exists(os.path.join(self.work, ".asimov")))
        self.assertEqual(
            _ledger_productions(project),
            {"GW150914_095045": [("get-data", "gwdata")]},
        )

    def test_events_add_to_existing_project(self):
        project = self._setup_project()
        os.chdir(project)
        result = CliRunner().invoke(
            gw, ["events", "add", "GW151226_033853", "--analyses", "get-data"]
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(
            _ledger_productions(project),
            {
                "GW150914_095045": [("get-data", "gwdata")],
                "GW151226_033853": [("get-data", "gwdata")],
            },
        )


class GwCliInputHandlingTests(unittest.TestCase):
    """Comma-separated lists, shell completion, and the type filter."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        _build_fixture_repo(self.tmpdir)
        _write(
            os.path.join(self.tmpdir, "analyses", "get-data", "standard.yaml"),
            """
            kind: analysis
            name: get-data-standard
            pipeline: gwdata
            """,
        )
        _write(
            os.path.join(self.tmpdir, "analyses", "pe-configurator", "standard.yaml"),
            """
            kind: analysis
            name: peconfigurator-standard
            pipeline: peconfigurator
            """,
        )
        env_patch = unittest.mock.patch.dict(os.environ, {"ASIMOV_DATA_PATH": self.tmpdir})
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_split_list_drops_blank_entries(self):
        from datafind.cli._util import split_list

        self.assertEqual(split_list("a, b,,c,"), ["a", "b", "c"])
        self.assertEqual(split_list(" , "), [])
        self.assertEqual(split_list(None), [])

    def test_setup_ignores_trailing_and_doubled_commas(self):
        result = CliRunner().invoke(
            gw,
            [
                "setup", "--name", "p",
                "--events", "GW150914_095045,",
                "--analyses", "production-default,,",
                "--dry-run",
            ],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn("not found", result.output)
        self.assertIn("Analyses: production-default\n", result.output)

    def test_events_add_completes_each_comma_separated_analysis(self):
        from datafind.cli.events import add_event

        param = next(p for p in add_event.params if p.name == "analyses")
        completions = param.shell_complete(None, "production-default,get-data-st")
        values = [getattr(c, "value", c) for c in completions]
        self.assertIn("production-default,get-data-standard", values)

    def test_type_filter_accepts_any_type_or_pipeline(self):
        for wanted, expected in (
            ("pe-configurator", "peconfigurator-standard"),
            ("gwdata", "get-data-standard"),
            ("BILBY", "production-default"),
        ):
            with self.subTest(type=wanted):
                result = CliRunner().invoke(gw, ["analyses", "list", "--type", wanted])
                self.assertEqual(result.exit_code, 0, result.output)
                self.assertIn(expected, result.output)

        result = CliRunner().invoke(gw, ["analyses", "list", "--type", "gwdata"])
        self.assertNotIn("production-default", result.output)

    def test_setup_finds_multi_document_analysis_file_in_override_path(self):
        # list_analyses() can't parse a multi-document file, so setup falls
        # back to looking for the file directly; that lookup has to use
        # ASIMOV_DATA_PATH rather than the default clone location.
        with open(os.path.join(self.tmpdir, "analyses", "bundle.yaml"), "w") as f:
            f.write("kind: analysis\nname: one\npipeline: bilby\n---\n"
                    "kind: analysis\nname: two\npipeline: bilby\n")
        result = CliRunner().invoke(
            gw,
            [
                "setup", "--name", "p",
                "--events", "GW150914_095045",
                "--analyses", "bundle",
                "--dry-run",
            ],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertNotIn("not found", result.output)
        self.assertIn("bundle.yaml", result.output)


class RepositoryRobustnessTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)

    def test_unreadable_metadata_triggers_an_update(self):
        from datafind.repository import AsimovDataRepository

        repo = AsimovDataRepository()
        repo.cache_dir = __import__("pathlib").Path(self.tmpdir)
        repo.metadata_file = repo.cache_dir / "metadata.yaml"
        repo.metadata_file.write_text("last_update: [this is not a date\n")
        self.assertTrue(repo._needs_update())

    def test_events_with_null_time_sort_last(self):
        _build_fixture_repo(self.tmpdir)
        _write(
            os.path.join(self.tmpdir, "events", "gwtc-2-1", "GWnull.yaml"),
            """
            kind: event
            name: GWnull
            event time: null
            """,
        )
        with unittest.mock.patch.dict(os.environ, {"ASIMOV_DATA_PATH": self.tmpdir}):
            events = get_repository().list_events()
        self.assertEqual([e["name"] for e in events], ["GW150914_095045", "GWnull"])


def _snapshot(files, top="data-main-abc123"):
    """A GitLab-style tar.gz snapshot: one top-level directory holding ``files``."""
    import io
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, content in files.items():
            data = textwrap.dedent(content).encode()
            info = tarfile.TarInfo(f"{top}/{name}" if top else name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


class FakeGitLab:
    """Stands in for requests.get against the GitLab API."""

    def __init__(self, commit, archive):
        self.commit, self.archive = commit, archive
        self.archive_requests = 0
        self.fail = False

    def __call__(self, url, params=None, timeout=None):
        import requests

        if self.fail:
            raise requests.ConnectionError("network is down")
        response = unittest.mock.Mock()
        response.raise_for_status = lambda: None
        if "/repository/commits/" in url:
            response.json = lambda: {"id": self.commit}
        elif url.endswith("/repository/archive.tar.gz"):
            self.archive_requests += 1
            assert params == {"sha": self.commit}
            response.content = self.archive
        else:
            raise AssertionError(f"unexpected request to {url}")
        return response


class RepositoryDownloadTests(unittest.TestCase):
    """The asimov-data snapshot download, without touching the network."""

    def setUp(self):
        from datafind.repository import AsimovDataRepository

        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        env_patch = unittest.mock.patch.dict(os.environ)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        os.environ.pop("ASIMOV_DATA_PATH", None)
        self.repo = AsimovDataRepository(cache_dir=self.tmpdir)
        self.gitlab = FakeGitLab(
            "aaa111",
            _snapshot({
                "events/gwtc-2-1/GW150914_095045.yaml": "kind: event\nname: GW150914_095045\n",
                "analyses/old.yaml": "kind: analysis\nname: old\n",
            }),
        )
        get_patch = unittest.mock.patch("datafind.repository.requests.get", self.gitlab)
        get_patch.start()
        self.addCleanup(get_patch.stop)

    def test_first_use_downloads_and_extracts_the_snapshot(self):
        root = self.repo.ensure_available()
        self.assertEqual(root, self.repo.repo_dir)
        self.assertTrue((root / "events" / "gwtc-2-1" / "GW150914_095045.yaml").is_file())
        self.assertEqual(self.repo._cached_commit(), "aaa111")
        self.assertEqual([e["name"] for e in self.repo.list_events()], ["GW150914_095045"])

    def test_update_with_no_new_commit_does_not_download_again(self):
        self.repo.ensure_available()
        self.repo.ensure_available(update=True)
        self.assertEqual(self.gitlab.archive_requests, 1)

    def test_new_commit_replaces_the_cached_copy(self):
        self.repo.ensure_available()
        self.gitlab.commit = "bbb222"
        self.gitlab.archive = _snapshot({"analyses/new.yaml": "kind: analysis\nname: new\n"})
        root = self.repo.ensure_available(update=True)
        self.assertTrue((root / "analyses" / "new.yaml").is_file())
        self.assertFalse((root / "analyses" / "old.yaml").exists())
        self.assertEqual(self.repo._cached_commit(), "bbb222")

    def test_failed_update_keeps_the_cached_copy(self):
        self.repo.ensure_available()
        self.gitlab.fail = True
        root = self.repo.ensure_available(update=True)
        self.assertTrue((root / "analyses" / "old.yaml").is_file())

    def test_failed_first_download_raises_a_clear_error(self):
        self.gitlab.fail = True
        with self.assertRaisesRegex(RuntimeError, "ASIMOV_DATA_PATH"):
            self.repo.ensure_available()

    def test_snapshot_cannot_write_outside_the_cache(self):
        self.gitlab.archive = _snapshot({"../escaped.yaml": "kind: analysis\n"}, top=None)
        with self.assertRaises(RuntimeError):
            self.repo.ensure_available()
        self.assertFalse(os.path.exists(os.path.join(self.tmpdir, "..", "escaped.yaml")))
        self.assertFalse(self.repo.repo_dir.exists())


class DependencyResolutionTests(unittest.TestCase):
    """Following ``needs:`` when choosing analyses."""

    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, True)
        _build_fixture_repo(self.tmpdir)
        blueprints = {
            "get-data/standard.yaml": """
                kind: analysis
                name: get-calibration
                pipeline: gwdata
                ---
                kind: analysis
                name: get-psd
                pipeline: gwdata
                """,
            "bilby/xphm.yaml": """
                kind: analysis
                name: bilby-xphm
                pipeline: bilby
                needs:
                  - get-calibration
                  - generate-psd
                """,
            "bayeswave/psd.yaml": """
                kind: analysis
                name: generate-psd
                pipeline: bayeswave
                needs:
                  - get-psd
                """,
            "priors-a.yaml": "kind: analysis\nname: get-priors\npipeline: peconfigurator\n",
            "priors-b.yaml": "kind: analysis\nname: get-priors\npipeline: peconfigurator\n",
            "needs-priors.yaml": """
                kind: analysis
                name: needs-priors
                pipeline: bilby
                needs:
                  - get-priors
                  - not-anywhere
                  - pipeline: bayeswave
                """,
            "loop-a.yaml": "kind: analysis\nname: loop-a\nneeds: [loop-b]\n",
            "loop-b.yaml": "kind: analysis\nname: loop-b\nneeds: [loop-a]\n",
        }
        for name, content in blueprints.items():
            _write(os.path.join(self.tmpdir, "analyses", name), content)
        env_patch = unittest.mock.patch.dict(os.environ, {"ASIMOV_DATA_PATH": self.tmpdir})
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.repo = get_repository()
        self.analyses = os.path.join(self.tmpdir, "analyses")

    def _resolve(self, *names):
        from pathlib import Path

        ordered, notes = self.repo.resolve_dependencies(
            [Path(self.analyses, n) for n in names]
        )
        rel = [(os.path.relpath(p, self.analyses), by) for p, by in ordered]
        return rel, notes

    def test_dependencies_are_added_recursively_and_ordered_first(self):
        ordered, notes = self._resolve("bilby/xphm.yaml")
        self.assertEqual(
            ordered,
            [
                ("get-data/standard.yaml", "bilby-xphm"),
                ("bayeswave/psd.yaml", "bilby-xphm"),
                ("bilby/xphm.yaml", None),
            ],
        )
        # get-psd, needed by generate-psd, comes from get-data/standard.yaml,
        # which was already added for get-calibration.
        self.assertEqual([level for level, _ in notes], ["info", "info"])

    def test_need_satisfied_within_the_same_file_adds_nothing(self):
        ordered, notes = self._resolve("production-default.yaml")
        self.assertEqual(ordered, [("production-default.yaml", None)])
        self.assertEqual(notes, [])

    def test_ambiguous_missing_and_conditional_needs_warn_without_adding(self):
        ordered, notes = self._resolve("needs-priors.yaml")
        self.assertEqual(ordered, [("needs-priors.yaml", None)])
        messages = [m for level, m in notes if level == "warning"]
        self.assertEqual(len(messages), 3)
        self.assertIn("more than one blueprint", messages[0])
        self.assertIn("priors-a.yaml", messages[0])
        self.assertIn("isn't in asimov-data", messages[1])
        self.assertIn("conditional", messages[2])

    def test_dependency_cycle_terminates(self):
        ordered, _ = self._resolve("loop-a.yaml")
        self.assertEqual(sorted(p for p, _ in ordered), ["loop-a.yaml", "loop-b.yaml"])

    def test_setup_applies_dependencies_before_the_chosen_analysis(self):
        result = CliRunner().invoke(
            gw,
            ["setup", "--name", "p", "--events", "GW150914_095045",
             "--analyses", "bilby-xphm", "--dry-run"],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Adding get-calibration", result.output)
        order = [result.output.index(f"Configuring {n} ") for n in ("standard", "psd", "bilby-xphm")]
        self.assertEqual(order, sorted(order))

    def test_no_dependencies_flag_only_warns(self):
        result = CliRunner().invoke(
            gw,
            ["setup", "--name", "p", "--events", "GW150914_095045",
             "--analyses", "bilby-xphm", "--no-dependencies", "--dry-run"],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("not adding dependencies", result.output)
        self.assertNotIn("Configuring standard ", result.output)
        self.assertIn("Configuring bilby-xphm ", result.output)


class GwCliHelpTests(unittest.TestCase):
    """Smoke tests that every command group wires up and shows help."""

    def test_help_text(self):
        for args in (
            ["--help"],
            ["events", "--help"],
            ["analyses", "--help"],
            ["setup", "--help"],
            ["quickstart", "--help"],
        ):
            result = CliRunner().invoke(gw, args)
            self.assertEqual(result.exit_code, 0, f"{args}: {result.output}")


if __name__ == "__main__":
    unittest.main()
