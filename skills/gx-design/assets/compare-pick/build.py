"""Build a compare-pick page from a manifest and reviewed screen captures."""

import argparse
import base64
from html import escape
import io
import json
import math
from pathlib import Path
import re
import sys

from PIL import Image


TEMPLATE = Path(__file__).with_name("index.template.html")
DATA_MARKER = "__COMPARE_PICK_DATA__"
TITLE_MARKER = "__COMPARE_PICK_TITLE__"
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
RESERVED_IDS = {"constructor", "prototype", "__proto__"}


def array(value, context):
    if not isinstance(value, list):
        raise ValueError(f"{context}: expected an array")
    return value


def record(value, context):
    if not isinstance(value, dict):
        raise ValueError(f"{context}: expected an object")
    return value


def label(value, context):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context}: expected non-empty text")
    return value.strip()


def identifier(value, context):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value) or value in RESERVED_IDS:
        raise ValueError(f"{context}: use a stable ID with letters, numbers, hyphens or underscores")
    return value


def positive_scale(value, context):
    if type(value) not in (int, float) or not 0 < value <= 8:
        raise ValueError(f"{context}: capture scale must be a number between 0 and 8")
    return value


def crop_box(value, context):
    box = array(value, context)
    if len(box) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in box):
        raise ValueError(f"{context}: expected [x, y, width, height] in CSS pixels")
    if min(box[0:2]) < 0 or min(box[2:4]) <= 0:
        raise ValueError(f"{context}: use non-negative coordinates and positive dimensions")
    return box


def capture_path(value, image_dir, context):
    relative = Path(label(value, context))
    if relative.anchor:
        raise ValueError(f"{context}: use a path relative to the image folder")
    path = (image_dir / relative).resolve()
    if not path.is_relative_to(image_dir) or not path.is_file():
        raise ValueError(f"{context}: image must be a file in the image folder ({value})")
    return path


def read_manifest(path, image_dir):
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:
            raise ValueError("YAML needs PyYAML. Use JSON or install PyYAML.") from exc
        try:
            raw = yaml.safe_load(raw)
        except yaml.YAMLError as exc:
            raise ValueError(f"invalid YAML: {exc}") from exc
    else:
        raw = json.loads(raw)
    data = record(raw, "manifest")
    image_dir = image_dir.resolve()
    if not image_dir.is_dir():
        raise ValueError("image folder does not exist")
    scale = positive_scale(data.get("scale", 1), "scale")
    items = array(data.get("items"), "items")
    if not items:
        raise ValueError("items: include at least one comparison")
    return {
        "title": label(data.get("title"), "title"),
        "roundId": identifier(data.get("roundId"), "roundId"),
        "items": parse_items(items, image_dir, scale),
    }


def parse_items(items, image_dir, scale):
    result = []
    seen = set()
    for position, item in enumerate(items, 1):
        item = record(item, f"item {position}")
        item_id = identifier(item.get("id"), f"item {position}.id")
        if item_id in seen:
            raise ValueError(f"{item_id}: duplicate item ID")
        seen.add(item_id)
        layout = item.get("layout", "columns")
        if layout not in ("columns", "stack"):
            raise ValueError(f"{item_id}.layout: expected columns or stack")
        options = array(item.get("options"), f"{item_id}.options")
        if len(options) not in (2, 3):
            raise ValueError(f"{item_id}: include two or three options")
        parsed = [parse_option(option, item_id, layout, image_dir, scale) for option in options]
        if len({option["id"] for option in parsed}) != len(parsed):
            raise ValueError(f"{item_id}: duplicate option ID")
        result.append({
            "id": item_id,
            "title": label(item.get("title"), f"{item_id}.title"),
            "screen": label(item.get("screen"), f"{item_id}.screen"),
            "layout": layout,
            "options": parsed,
        })
    return result


def parse_option(option, item_id, layout, image_dir, scale):
    option = record(option, f"{item_id}.option")
    option_id = identifier(option.get("id"), f"{item_id}.option.id")
    context = f"{item_id}/{option_id}"
    images = array(option.get("images", []), f"{context}.images")
    captures = [parse_capture(image, context, layout, image_dir, scale) for image in images]
    if len({capture["id"] for capture in captures}) != len(captures):
        raise ValueError(f"{context}: duplicate image ID")
    return {
        "id": option_id,
        "label": label(option.get("label"), f"{context}.label"),
        "description": label(option.get("description"), f"{context}.description"),
        "images": captures,
    }


def parse_capture(image, option_context, layout, image_dir, scale):
    image = record(image, f"{option_context}.image")
    image_id = identifier(image.get("id"), f"{option_context}.image.id")
    context = f"{option_context}/{image_id}"
    box = crop_box(image["crop"], f"{context}.crop") if "crop" in image else None
    if box and box[2] > 800 and layout == "columns":
        raise ValueError(f"{context}: use stack for crops wider than 800 CSS px")
    return {
        "id": image_id,
        "caption": label(image.get("caption"), f"{context}.caption"),
        "file": capture_path(image.get("file"), image_dir, f"{context}.file"),
        "crop": box,
        "scale": positive_scale(image.get("scale", scale), f"{context}.scale"),
    }


def pixel_box(box, scale, size, context):
    x, y, width, height = box
    left, top, right, bottom = (
        round(v * scale) for v in (x, y, x + width, y + height)
    )
    if not (0 <= left < right <= size[0] and 0 <= top < bottom <= size[1]):
        raise ValueError(f"{context}: crop {box} at scale {scale} is outside {size}")
    return left, top, right, bottom


def cut_image(source, capture, context):
    box = capture["crop"]
    return source.crop(pixel_box(box, capture["scale"], source.size, context)) if box else source


def region_of(box, size):
    """Where a crop sits in its capture, as fractions the viewer can outline at any size."""
    left, top, right, bottom = box
    width, height = size
    return [round(v, 4) for v in (left / width, top / height, (right - left) / width, (bottom - top) / height)]


def fit_image(image, width, height=None):
    ratio = min(1, width / image.width, (height or image.height) / image.height)
    if ratio == 1:
        return image
    size = (max(1, round(image.width * ratio)), max(1, round(image.height * ratio)))
    return image.resize(size, Image.Resampling.LANCZOS)


def webp_uri(image, quality):
    output = io.BytesIO()
    # Method 2 encodes about three times faster than 4 for files a few percent larger.
    image.save(output, "WEBP", quality=quality, method=2)
    return "data:image/webp;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def encode_captures(data):
    full = {}
    full_keys = {}
    decoded = {}
    thumbnails = {}

    def capture_pixels(path):
        # Items on one screen share a capture. A few stay decoded; holding them all could fill memory.
        if path not in decoded:
            if len(decoded) >= 6:
                decoded.pop(next(iter(decoded)))
            with Image.open(path) as original:
                decoded[path] = original.convert("RGB")
        return decoded[path]

    for item in data["items"]:
        for option in item["options"]:
            images = []
            for capture in option["images"]:
                key = f"{item['id']}/{option['id']}/{capture['id']}"
                path = capture["file"]
                source = capture_pixels(path)
                box = capture["crop"] and pixel_box(capture["crop"], capture["scale"], source.size, key)
                width = min(1500, round(800 * capture["scale"])) if (
                    item["layout"] == "columns" and capture["crop"] is None
                ) else 1500
                same_picture = (path, box, width)
                if same_picture not in thumbnails:
                    crop = source.crop(box) if box else source
                    thumbnails[same_picture] = webp_uri(fit_image(crop, max(1, width)), 86)
                image = {
                    "id": capture["id"],
                    "caption": capture["caption"],
                    "thumbnail": thumbnails[same_picture],
                }
                if box:
                    image["region"] = region_of(box, source.size)
                if path in full_keys:
                    image["fullKey"] = full_keys[path]
                else:
                    full[key] = webp_uri(fit_image(source, 2000), 80)
                    full_keys[path] = key
                images.append(image)
            option["images"] = images
    return full


def build(manifest, image_dir, output_dir, template_path=TEMPLATE, view_only=False):
    input_paths = {manifest.resolve(), template_path.resolve()}
    if any((output_dir / name).resolve() in input_paths for name in ("index.html", "full.json")):
        raise ValueError("choose an output folder that will preserve the manifest and template")
    data = read_manifest(manifest, image_dir)
    template = template_path.read_text(encoding="utf-8")
    if template.count(DATA_MARKER) != 1:
        raise ValueError("compare-pick template must contain a single data marker")
    full = encode_captures(data)
    if view_only:
        # Said by whoever builds the page, never by the manifest: the page then offers nothing to pick or send.
        data["viewOnly"] = True
    inline = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    # The title goes in first so that page data can never be mistaken for its marker.
    html = template.replace(TITLE_MARKER, escape(data["title"])).replace(DATA_MARKER, inline)
    full_json = json.dumps(full, separators=(",", ":"))
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "full.json").write_text(full_json, encoding="utf-8")
    (output_dir / "index.html").write_text(html, encoding="utf-8")
    sizes = {name: (output_dir / name).stat().st_size for name in ("index.html", "full.json")}
    print(f"{len(data['items'])} items at {output_dir}")
    for name, limit in (("index.html", 2), ("full.json", 5)):
        size = sizes[name] / 1_000_000
        print(f"{name}: {size:.2f} MB")
        if size > limit:
            print(f"{name} exceeds the {limit} MB target. Check crop sizes or split the round.", file=sys.stderr)
    if len(data["items"]) > 20:
        print("This round exceeds about 20 items. Consider splitting it by screen.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="item manifest in JSON or YAML")
    parser.add_argument("image_dir", type=Path, help="folder containing captures")
    parser.add_argument("output_dir", type=Path, help="review round output folder")
    parser.add_argument("--template", type=Path, default=TEMPLATE, help="custom compare-pick HTML template")
    parser.add_argument("--view-only", action="store_true",
                        help="show the comparison without pick buttons, memos or sending")
    args = parser.parse_args()
    try:
        build(args.manifest, args.image_dir, args.output_dir, args.template, args.view_only)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
