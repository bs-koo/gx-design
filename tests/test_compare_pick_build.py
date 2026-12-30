"""compare-pick page build: what the generated page carries, and which manifests are refused."""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    from PIL import Image
except ImportError:
    Image = None


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "skills/gx-design/assets/compare-pick"


def load_build():
    # build.py is imported by its sibling tools as `build`, so it is loaded under that name.
    spec = importlib.util.spec_from_file_location("build", TOOLS / "build.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["build"] = module
    spec.loader.exec_module(module)
    return module


def option(option_id, images):
    return {"id": option_id, "label": option_id, "description": "설명", "images": images}


def image(file, crop=None, image_id="main"):
    entry = {"id": image_id, "caption": "화면", "file": file}
    if crop:
        entry["crop"] = crop
    return entry


@unittest.skipUnless(Image, "Pillow is required to build a compare-pick page")
class BuildTests(unittest.TestCase):
    def setUp(self):
        self.build = load_build()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.captures = self.root / "captures"
        self.captures.mkdir()
        for name, color in (("before.png", "#d8dee9"), ("after.png", "#a3be8c")):
            Image.new("RGB", (400, 300), color).save(self.captures / name)

    def manifest(self, items=None, **fields):
        data = {
            "title": "화면 비교",
            "roundId": "round-1",
            "items": items or [self.item()],
        }
        data.update(fields)
        return data

    def item(self, before=None, after=None, **fields):
        entry = {
            "id": "CH-01",
            "title": "검색 입력 칸",
            "screen": "목록 화면",
            "layout": "columns",
            "options": [
                option("before", [image("before.png")] if before is None else before),
                option("after", [image("after.png")] if after is None else after),
            ],
        }
        entry.update(fields)
        return entry

    def run_build(self, manifest, **options):
        path = self.root / "items.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        output = self.root / "review"
        self.build.build(path, self.captures, output, **options)
        html = (output / "index.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script type="application/json" id="compare-pick-data">(.*?)</script>', html, re.S)
        full = json.loads((output / "full.json").read_text(encoding="utf-8"))
        return html, json.loads(embedded.group(1)), full

    def built_images(self, manifest, option_index=0):
        _, data, _ = self.run_build(manifest)
        return data["items"][0]["options"][option_index]["images"]

    def test_document_title_is_written_into_the_page_escaped(self):
        html, _, _ = self.run_build(self.manifest(title="A & B <시안>"))
        self.assertIn("<title>A &amp; B &lt;시안&gt;</title>", html)

    def test_cropped_image_records_where_it_sits_in_the_capture(self):
        images = self.built_images(self.manifest([self.item(before=[image("before.png", [100, 60, 200, 120])])]))
        self.assertEqual(images[0]["region"], [0.25, 0.2, 0.5, 0.4])

    def test_region_follows_the_capture_scale(self):
        manifest = self.manifest([self.item(before=[image("before.png", [50, 30, 100, 60])])], scale=2)
        self.assertEqual(self.built_images(manifest)[0]["region"], [0.25, 0.2, 0.5, 0.4])

    def test_whole_capture_has_no_region(self):
        self.assertNotIn("region", self.built_images(self.manifest())[0])

    def test_capture_used_twice_is_stored_once_for_the_viewer(self):
        before = [image("before.png"), image("before.png", [0, 0, 200, 100], image_id="detail")]
        _, data, full = self.run_build(self.manifest([self.item(before=before, after=[])]))
        images = data["items"][0]["options"][0]["images"]
        self.assertEqual(list(full), ["CH-01/before/main"])
        self.assertEqual(images[1]["fullKey"], "CH-01/before/main")

    def test_item_text_cannot_close_the_embedded_data(self):
        html, data, _ = self.run_build(self.manifest([self.item(title="</script><b>검색")]))
        self.assertNotIn("</script><b>", html)
        self.assertEqual(data["items"][0]["title"], "</script><b>검색")

    def test_side_by_side_crop_wider_than_800_is_refused(self):
        Image.new("RGB", (1000, 300), "#eceff4").save(self.captures / "wide.png")
        wide = self.manifest([self.item(before=[image("wide.png", [0, 0, 801, 100])])])
        with self.assertRaisesRegex(ValueError, "stack"):
            self.run_build(wide)

    def test_wide_crop_is_accepted_when_stacked(self):
        Image.new("RGB", (1000, 300), "#eceff4").save(self.captures / "wide.png")
        stacked = self.manifest([self.item(before=[image("wide.png", [0, 0, 801, 100])], layout="stack")])
        self.assertEqual(self.built_images(stacked)[0]["region"], [0.0, 0.0, 0.801, 0.3333])

    def test_capture_outside_the_image_folder_is_refused(self):
        Image.new("RGB", (10, 10)).save(self.root / "private.png")
        with self.assertRaisesRegex(ValueError, "image folder"):
            self.run_build(self.manifest([self.item(before=[image("../private.png")])]))

    def test_crop_beyond_the_capture_is_refused(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.run_build(self.manifest([self.item(before=[image("before.png", [300, 200, 200, 200])])]))

    def test_item_with_a_single_option_is_refused(self):
        single = self.item()
        single["options"] = single["options"][:1]
        with self.assertRaisesRegex(ValueError, "two or three"):
            self.run_build(self.manifest([single]))

    def test_bundled_example_builds_from_its_own_captures(self):
        output = self.root / "example-review"
        self.build.build(TOOLS / "example.json", TOOLS / "example", output)
        html = (output / "index.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script type="application/json" id="compare-pick-data">(.*?)</script>', html, re.S)
        items = json.loads(embedded.group(1))["items"]
        self.assertEqual([item["id"] for item in items], ["CH-01", "CH-02", "CH-03", "CH-04"])
        self.assertLess((output / "index.html").stat().st_size, 2_000_000)

    def test_repeated_item_id_is_refused(self):
        with self.assertRaisesRegex(ValueError, "duplicate item"):
            self.run_build(self.manifest([self.item(), self.item()]))

    def test_page_asks_for_a_pick_unless_told_otherwise(self):
        _, data, _ = self.run_build(self.manifest())
        self.assertNotIn("viewOnly", data)

    def test_view_only_build_marks_the_page_as_having_nothing_to_pick(self):
        _, data, _ = self.run_build(self.manifest(), view_only=True)
        self.assertIs(data["viewOnly"], True)

    def test_manifest_cannot_switch_picking_off_by_itself(self):
        _, data, _ = self.run_build(self.manifest(viewOnly=True))
        self.assertNotIn("viewOnly", data)

    def test_view_only_flag_is_offered_on_the_command_line(self):
        output = self.root / "view"
        result = subprocess.run(
            [sys.executable, "-B", str(TOOLS / "build.py"), str(TOOLS / "example.json"), str(TOOLS / "example"),
             str(output), "--view-only"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        html = (output / "index.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script type="application/json" id="compare-pick-data">(.*?)</script>', html, re.S)
        self.assertIs(json.loads(embedded.group(1))["viewOnly"], True)


if __name__ == "__main__":
    unittest.main()
