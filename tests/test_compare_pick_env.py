"""compare-pick environment probe: which local Python can build, check and serve."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "skills/gx-design/assets/compare-pick"
READY = {
    "python": "/usr/bin/python3",
    "version": "3.12.0",
    "python_ok": True,
    "pillow": "11.0.0",
    "webp": True,
    "yaml": False,
    "playwright": True,
    "browser": "chrome",
    "loopback": True,
}


def load_probe():
    spec = importlib.util.spec_from_file_location("compare_pick_env", TOOLS / "env.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.probe = load_probe()

    def test_complete_interpreter_supports_every_route(self):
        self.assertEqual(
            self.probe.routes(READY), {"build": True, "capture": True, "check": True, "serve": True})

    def test_build_needs_pillow(self):
        report = dict(READY, pillow=None, webp=False)
        self.assertEqual(
            self.probe.routes(report), {"build": False, "capture": True, "check": True, "serve": True})

    def test_build_needs_webp_support_in_pillow(self):
        report = dict(READY, webp=False)
        self.assertEqual(
            self.probe.routes(report), {"build": False, "capture": True, "check": True, "serve": True})

    def test_capture_and_check_need_a_browser_that_launches(self):
        report = dict(READY, browser=None)
        self.assertEqual(
            self.probe.routes(report), {"build": True, "capture": False, "check": False, "serve": True})

    def test_blocked_loopback_still_allows_build_and_capture(self):
        report = dict(READY, loopback=False)
        self.assertEqual(
            self.probe.routes(report), {"build": True, "capture": True, "check": False, "serve": False})

    def test_python_older_than_the_tools_support_has_no_route(self):
        report = dict(READY, version="3.8.10", python_ok=False)
        self.assertEqual(
            self.probe.routes(report), {"build": False, "capture": False, "check": False, "serve": False})


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        self.probe = load_probe()

    def test_current_interpreter_is_kept_when_another_is_no_better(self):
        current = dict(READY, python="/current/python")
        other = dict(READY, python="/other/python")
        self.assertEqual(self.probe.choose([current, other])["python"], "/current/python")

    def test_interpreter_that_can_build_replaces_one_that_cannot(self):
        current = dict(READY, python="/current/python", pillow=None, webp=False)
        other = dict(READY, python="/other/python", browser=None)
        self.assertEqual(self.probe.choose([current, other])["python"], "/other/python")

    def test_browser_support_breaks_a_tie_between_builders(self):
        current = dict(READY, python="/current/python", playwright=False, browser=None)
        other = dict(READY, python="/other/python")
        self.assertEqual(self.probe.choose([current, other])["python"], "/other/python")


class MissingStepTests(unittest.TestCase):
    def setUp(self):
        self.probe = load_probe()

    def test_complete_interpreter_needs_nothing(self):
        self.assertEqual(self.probe.missing_steps(READY), [])

    def test_pillow_is_installed_into_the_reported_interpreter(self):
        report = dict(READY, python=r"C:\Program Files\Python312\python.exe", pillow=None, webp=False)
        self.assertEqual(
            self.probe.missing_steps(report),
            [r'"C:\Program Files\Python312\python.exe" -m pip install --upgrade pillow'],
        )

    def test_missing_playwright_is_installed_before_any_browser_download(self):
        # An installed Chrome or Edge may already serve; only a later probe can tell.
        report = dict(READY, playwright=False, browser=None)
        self.assertEqual(self.probe.missing_steps(report), ['"/usr/bin/python3" -m pip install playwright'])

    def test_browser_is_downloaded_when_playwright_finds_none(self):
        report = dict(READY, browser=None)
        self.assertEqual(self.probe.missing_steps(report), ['"/usr/bin/python3" -m playwright install chromium'])

    def test_skipped_browser_probe_suggests_no_browser_download(self):
        report = dict(READY, browser=None)
        self.assertEqual(self.probe.missing_steps(report, browser_checked=False), [])

    def test_old_python_is_the_only_step_until_it_is_replaced(self):
        report = dict(READY, version="3.8.10", python_ok=False, pillow=None, webp=False)
        steps = self.probe.missing_steps(report)
        self.assertEqual(len(steps), 1)
        self.assertIn("3.9", steps[0])
        self.assertNotIn("pip install", steps[0])


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.probe = load_probe()

    def test_current_interpreter_report_matches_this_process(self):
        report = self.probe.probe(browser=False)
        self.assertEqual(report["python"], sys.executable)
        self.assertEqual(report["version"], ".".join(str(part) for part in sys.version_info[:3]))
        self.assertIs(report["python_ok"], True)
        self.assertIsNone(report["browser"])
        self.assertIsInstance(report["loopback"], bool)

    def test_project_virtual_environment_is_offered(self):
        with tempfile.TemporaryDirectory() as temp_name:
            project = Path(temp_name)
            for relative in (".venv/Scripts/python.exe", ".venv/bin/python"):
                interpreter = project / relative
                interpreter.parent.mkdir(parents=True)
                interpreter.write_bytes(b"")
            found = [Path(path) for path in self.probe.other_interpreters(project)]
        self.assertTrue(
            {project / ".venv/Scripts/python.exe", project / ".venv/bin/python"} <= set(found),
            found,
        )

    def test_current_interpreter_is_not_offered_again(self):
        with tempfile.TemporaryDirectory() as temp_name:
            found = self.probe.other_interpreters(Path(temp_name))
        current = self.probe.identity(sys.executable)
        self.assertNotIn(current, [self.probe.identity(path) for path in found])

    def test_base_alias_is_skipped_but_virtual_environments_sharing_it_are_kept(self):
        with tempfile.TemporaryDirectory() as temp_name:
            project = Path(temp_name)
            base = project / "bin/python3.10"
            alias = project / "bin/python3"
            first = project / ".venv/bin/python"
            second = project / "venv/bin/python"
            for executable in (base, alias, first, second):
                executable.parent.mkdir(parents=True, exist_ok=True)
                executable.touch()
            for executable in (first, second):
                (executable.parent.parent / "pyvenv.cfg").touch()

            real_resolve = Path.resolve

            def resolve(path, *args, **kwargs):
                if path in (alias, first, second):
                    return real_resolve(base, *args, **kwargs)
                return real_resolve(path, *args, **kwargs)

            with patch.object(Path, "resolve", resolve), \
                 patch.object(self.probe.sys, "executable", str(base)), \
                 patch.object(self.probe, "launcher_paths", return_value=[]), \
                 patch.object(self.probe.shutil, "which", return_value=str(alias)), \
                 patch.dict(os.environ, {"VIRTUAL_ENV": ""}):
                self.assertEqual(self.probe.other_interpreters(project), [str(first), str(second)])

    def test_file_that_is_not_python_is_reported_as_unusable(self):
        with tempfile.TemporaryDirectory() as temp_name:
            broken = Path(temp_name) / "python.exe"
            broken.write_bytes(b"not an interpreter")
            self.assertIsNone(self.probe.probe_other(str(broken), browser=False))

    def test_another_interpreter_reports_its_own_state(self):
        report = self.probe.probe_other(sys.executable, browser=False)
        self.assertEqual(report["python"], sys.executable)
        self.assertIsNone(report["browser"])


class CommandLineTests(unittest.TestCase):
    def run_probe(self, *arguments):
        return subprocess.run(
            [sys.executable, str(TOOLS / "env.py"), "--skip-browser", *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )

    def test_report_names_the_interpreter_tools_and_routes(self):
        result = self.run_probe("--no-search")
        report = json.loads(result.stdout)
        self.assertEqual(report["use"], sys.executable)
        self.assertEqual(Path(report["tools"]), TOOLS)
        self.assertEqual(set(report["routes"]), {"build", "capture", "check", "serve"})
        self.assertIs(report["routes"]["check"], False)
        self.assertEqual([entry["python"] for entry in report["interpreters"]], [sys.executable])

    def test_exit_status_says_whether_a_page_can_be_built(self):
        result = self.run_probe("--no-search")
        can_build = json.loads(result.stdout)["routes"]["build"]
        self.assertEqual(result.returncode, 0 if can_build else 1)

    def test_report_survives_a_korean_install_path_on_an_ascii_console(self):
        with tempfile.TemporaryDirectory() as temp_name:
            installed = Path(temp_name) / "비교 도구"
            installed.mkdir()
            shutil.copyfile(TOOLS / "env.py", installed / "env.py")
            result = subprocess.run(
                [sys.executable, str(installed / "env.py"), "--skip-browser", "--no-search"],
                capture_output=True,
                text=True,
                encoding="ascii",
                env=dict(os.environ, PYTHONIOENCODING="ascii"),
                timeout=120,
            )
            self.assertEqual(Path(json.loads(result.stdout)["tools"]), installed.resolve())


if __name__ == "__main__":
    unittest.main()
