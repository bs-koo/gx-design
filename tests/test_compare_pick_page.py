"""compare-pick in a real browser: the page checks and the capture tool.

These start a browser, so they run only with GX_BROWSER_TESTS=1, like the other browser tests.
"""
import functools
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "skills/gx-design/assets/compare-pick"
PAGE = """<!doctype html><meta charset="utf-8">
<style>body{margin:0;background:#fff}#name{position:absolute;left:0;top:0;width:100px;height:100px;background:#f00}</style>
<div id="name"></div>"""


def run_tool(name, *arguments):
    return subprocess.run(
        [sys.executable, str(TOOLS / name), *map(str, arguments)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
    )


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


@unittest.skipUnless(os.environ.get("GX_BROWSER_TESTS") == "1", "set GX_BROWSER_TESTS=1 to run browser tests")
@unittest.skipUnless(Image, "Pillow is required")
class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def serve_page(self):
        (self.root / "site").mkdir()
        (self.root / "site" / "index.html").write_text(PAGE, encoding="utf-8")
        handler = functools.partial(QuietHandler, directory=str(self.root / "site"))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return "http://127.0.0.1:%d/index.html" % server.server_port

    def test_bundled_example_passes_every_page_check(self):
        built = run_tool("build.py", TOOLS / "example.json", TOOLS / "example", self.root / "review")
        self.assertEqual(built.returncode, 0, built.stderr)
        checked = run_tool("check.py", self.root / "review")
        self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_view_only_page_shows_the_comparison_and_offers_nothing_to_pick(self):
        built = run_tool("build.py", TOOLS / "example.json", TOOLS / "example", self.root / "view", "--view-only")
        self.assertEqual(built.returncode, 0, built.stderr)
        checked = run_tool("check.py", self.root / "view")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn('"mode": "view"', checked.stdout)
        self.assertNotIn("local_submission", checked.stdout)

    def test_capture_has_the_requested_size_at_the_requested_scale(self):
        shot = self.root / "shot.png"
        result = run_tool("capture.py", self.serve_page(), shot, "--width", 800, "--height", 500, "--scale", 1.5)
        self.assertEqual(result.returncode, 0, result.stderr)
        with Image.open(shot) as image:
            self.assertEqual(image.size, (1200, 750))
            self.assertEqual(image.convert("RGB").getpixel((75, 75)), (255, 0, 0))

    def test_hidden_element_is_blanked_without_moving_the_layout(self):
        shot = self.root / "shot.png"
        result = run_tool("capture.py", self.serve_page(), shot, "--width", 800, "--height", 500, "--scale", 1,
                          "--hide", "#name")
        self.assertEqual(result.returncode, 0, result.stderr)
        with Image.open(shot) as image:
            self.assertEqual(image.convert("RGB").getpixel((50, 50)), (255, 255, 255))

    def test_box_reports_where_an_element_sits_so_the_crop_needs_no_measuring(self):
        shot = self.root / "shot.png"
        result = run_tool("capture.py", self.serve_page(), shot, "--width", 800, "--height", 500, "--scale", 1,
                          "--box", "#name", "--pad", 10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(json.dumps({"box": "#name", "crop": [0, 0, 110, 110]}), result.stdout)
        self.assertTrue(shot.exists())

    def test_box_that_matches_nothing_fails_without_leaving_a_capture(self):
        shot = self.root / "shot.png"
        result = run_tool("capture.py", self.serve_page(), shot, "--box", "#missing")
        self.assertEqual(result.returncode, 1, "a failed capture, not a refused command line: " + result.stderr)
        self.assertIn("#missing", result.stderr)
        self.assertFalse(shot.exists())

    def test_shot_list_is_taken_with_a_single_browser(self):
        spec = importlib.util.spec_from_file_location("compare_pick_capture", TOOLS / "capture.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)
        launch, launches = tool.launch_browser, []
        tool.launch_browser = lambda *arguments: launches.append(1) or launch(*arguments)
        url = self.serve_page()
        shots = [{"url": url, "output": self.root / name, "wait_for": None, "boxes": boxes}
                 for name, boxes in (("before.png", []), ("after.png", ["#name"]))]
        results = [crops for _, crops in tool.capture(shots, width=800, height=500, scale=1)]
        self.assertEqual(launches, [1])
        self.assertEqual(results, [[], [{"box": "#name", "crop": [0, 0, 100, 100]}]])
        for shot in shots:
            with Image.open(shot["output"]) as image:
                self.assertEqual(image.size, (800, 500))

    def test_page_that_does_not_open_fails_without_leaving_a_capture(self):
        shot = self.root / "shot.png"
        result = run_tool("capture.py", "http://127.0.0.1:9/none", shot)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(shot.exists())


if __name__ == "__main__":
    unittest.main()
