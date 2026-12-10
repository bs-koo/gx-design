"""Find a local Python that can capture, build, check and serve a compare-pick page."""

import argparse
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path


# This file must keep running on older Pythons so that it can report them as too old.
MINIMUM_PYTHON = (3, 9)
ROUTES = ("build", "capture", "check", "serve")
BROWSER_CHANNELS = (None, "chrome", "msedge")
REPORT_KEYS = ("python", "version", "python_ok", "pillow", "webp", "yaml", "playwright", "browser", "loopback")


def has_module(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def pillow_support():
    try:
        import PIL
        from PIL import features
    except ImportError:
        return None, False
    return PIL.__version__, bool(features.check("webp"))


def launchable_browser():
    """Name the first browser check.py could launch, trying the same channels in the same order."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        return None
    try:
        with sync_playwright() as playwright:
            for channel in BROWSER_CHANNELS:
                try:
                    playwright.chromium.launch(channel=channel).close()
                except Error:
                    continue
                return channel or "chromium"
    except Exception:  # the Playwright driver itself could not start
        return None
    return None


def loopback_opens():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            socket.create_connection(listener.getsockname(), timeout=2).close()
    except OSError:
        return False
    return True


def probe(browser=True):
    """Describe the Python running this check."""
    pillow, webp = pillow_support()
    playwright = has_module("playwright")
    return {
        "python": sys.executable,
        "version": ".".join(str(part) for part in sys.version_info[:3]),
        "python_ok": sys.version_info[:2] >= MINIMUM_PYTHON,
        "pillow": pillow,
        "webp": webp,
        "yaml": has_module("yaml"),
        "playwright": playwright,
        "browser": launchable_browser() if browser and playwright else None,
        "loopback": loopback_opens(),
    }


def routes(report):
    ready = report["python_ok"]
    return {
        "build": bool(ready and report["pillow"] and report["webp"]),
        "capture": bool(ready and report["browser"]),
        "check": bool(ready and report["browser"] and report["loopback"]),
        "serve": bool(ready and report["loopback"]),
    }


def choose(reports):
    """Return the first report that supports the most routes, weighing build first."""
    return max(reports, key=lambda report: tuple(routes(report)[name] for name in ROUTES))


def missing_steps(report, browser_checked=True):
    """Commands that would complete the reported interpreter. They change the machine: ask first."""
    if not report["python_ok"]:
        return ["Install Python %d.%d or newer, then run this check with it." % MINIMUM_PYTHON]
    python = '"%s"' % report["python"]
    steps = []
    if not (report["pillow"] and report["webp"]):
        steps.append(python + " -m pip install --upgrade pillow")
    if not report["playwright"]:
        # An installed Chrome or Edge may already serve, so the next run decides about a download.
        steps.append(python + " -m pip install playwright")
    elif browser_checked and not report["browser"]:
        steps.append(python + " -m playwright install chromium")
    return steps


def launcher_paths():
    """Interpreters registered with the Windows `py` launcher."""
    launcher = shutil.which("py")
    if not launcher:
        return []
    try:
        listing = subprocess.run(
            [launcher, "-0p"], capture_output=True, text=True, errors="replace", timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return re.findall(r"(?m)([A-Za-z]:\\.+?\.exe)[ \t]*\*?[ \t]*$", listing)


def identity(path):
    executable = Path(os.path.abspath(str(path)))
    environment = None
    # Python checks for pyvenv.cfg before following the executable symlink.
    for folder in (executable.parent, executable.parent.parent):
        if (folder / "pyvenv.cfg").is_file():
            environment = os.path.normcase(str(folder.resolve()))
            break
    return os.path.normcase(str(executable.resolve())), environment


def other_interpreters(project):
    """Other Python executables on this machine, the project's own environments first."""
    paths = []
    for root in (os.environ.get("VIRTUAL_ENV"), project / ".venv", project / "venv"):
        if root:
            paths += [Path(root) / "Scripts" / "python.exe", Path(root) / "bin" / "python"]
    paths += launcher_paths()
    names = ["python3", "python"] + ["python3.%d" % minor for minor in range(14, 8, -1)]
    paths += [shutil.which(name) for name in names]
    seen = {identity(sys.executable)}
    found = []
    for path in paths:
        if not path:
            continue
        try:
            if not Path(path).is_file():
                continue
            key = identity(path)
        except (OSError, RuntimeError):  # unusable execution aliases or symlink loops
            continue
        if key not in seen:
            seen.add(key)
            found.append(str(path))
    return found


def probe_other(python, browser=True):
    """Ask another interpreter to describe itself. None means it cannot run this check."""
    command = [python, str(Path(__file__).resolve()), "--no-search"]
    if not browser:
        command.append("--skip-browser")
    try:
        output = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        ).stdout
        report = json.loads(output)["interpreters"][0]
    except (OSError, subprocess.SubprocessError, ValueError, LookupError, TypeError):
        return None
    if not isinstance(report, dict) or any(key not in report for key in REPORT_KEYS):
        return None
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-search", action="store_true", help="describe only the Python running this check")
    parser.add_argument("--skip-browser", action="store_true",
                        help="do not launch a browser; capture and check are then reported as unavailable")
    args = parser.parse_args()
    browser = not args.skip_browser
    reports = [probe(browser)]
    if not args.no_search and not all(routes(reports[0]).values()):
        for python in other_interpreters(Path.cwd()):
            report = probe_other(python, browser)
            if report:
                reports.append(report)
    chosen = choose(reports)
    result = {
        "use": chosen["python"],
        "tools": str(Path(__file__).resolve().parent),
        "routes": routes(chosen),
        "missing": missing_steps(chosen, browser_checked=browser),
        "interpreters": [dict(report, routes=routes(report)) for report in reports],
    }
    # ASCII-only output survives consoles and hosts that do not decode UTF-8.
    print(json.dumps(result, indent=2))
    return 0 if result["routes"]["build"] else 1


if __name__ == "__main__":
    sys.exit(main())
