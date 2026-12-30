"""compare-pick capture: where an element sits in a capture, so a crop needs no measuring by eye."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "skills/gx-design/assets/compare-pick"


def load_capture():
    spec = importlib.util.spec_from_file_location("compare_pick_capture", TOOLS / "capture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(importlib.util.find_spec("playwright"), "capture.py loads only where Playwright is installed")
class CropAroundTests(unittest.TestCase):
    def setUp(self):
        self.crop_around = load_capture().crop_around

    def test_crop_is_the_element_widened_by_the_padding(self):
        element = {"x": 100, "y": 50, "width": 200, "height": 40}
        self.assertEqual(self.crop_around(element, 12, (1600, 1000)), [88, 38, 224, 64])

    def test_padding_stops_at_the_edge_of_the_capture(self):
        element = {"x": 4, "y": 0, "width": 100, "height": 100}
        self.assertEqual(self.crop_around(element, 10, (110, 105)), [0, 0, 110, 105])

    def test_fractional_position_is_widened_to_whole_pixels(self):
        element = {"x": 10.4, "y": 20.6, "width": 99.2, "height": 30.1}
        self.assertEqual(self.crop_around(element, 0, (800, 500)), [10, 20, 100, 31])

    def test_element_reaching_past_the_capture_is_refused(self):
        below_the_fold = {"x": 0, "y": 900, "width": 100, "height": 200}
        with self.assertRaisesRegex(ValueError, "--full-page"):
            self.crop_around(below_the_fold, 0, (1600, 1000))


@unittest.skipUnless(importlib.util.find_spec("playwright"), "capture.py loads only where Playwright is installed")
class ShotListTests(unittest.TestCase):
    """One browser takes every listed shot, because closing it can take far longer than a capture."""

    def setUp(self):
        self.read_shots = load_capture().read_shots
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "shots.json"

    def shots(self, value):
        self.path.write_text(json.dumps(value), encoding="utf-8")
        return self.read_shots(self.path, wait_for="main", boxes=[".search"])

    def test_each_shot_takes_the_shared_settings_unless_it_names_its_own(self):
        shots = self.shots([
            {"url": "http://localhost/before", "output": "before.png"},
            {"url": "http://localhost/after", "output": "after.png", "waitFor": ".list", "boxes": []},
        ])
        self.assertEqual(shots, [
            {"url": "http://localhost/before", "output": Path("before.png"), "wait_for": "main", "boxes": [".search"]},
            {"url": "http://localhost/after", "output": Path("after.png"), "wait_for": ".list", "boxes": []},
        ])

    def test_list_that_cannot_be_followed_is_refused_before_a_browser_starts(self):
        shot = {"url": "http://localhost/", "output": "a.png"}
        for reason, value in {
            "at least one": [],
            "url and output": [{"url": "http://localhost/"}],
            "unknown": [dict(shot, viewport=400)],
            ".png": [dict(shot, output="a.jpg")],
            "same output": [shot, shot],
            "boxes": [dict(shot, boxes=".search")],
        }.items():
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.shots(value)


if __name__ == "__main__":
    unittest.main()
