"""Mark CSS-pixel coordinates on a capture without changing the source image."""

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw

from build import crop_box, pixel_box, positive_scale


def ticks(start, length, step):
    first = math.ceil(start / step) * step
    return range(first, math.ceil(start + length), step)


def draw_grid(source, scale, step, crop):
    if crop:
        bounds = pixel_box(crop, scale, source.size, "grid")
        left, top = bounds[:2]
        source = source.crop(bounds)
        x, y, width, height = crop
    else:
        left, top = 0, 0
        x, y = 0, 0
        width, height = source.width / scale, source.height / scale
    overlay = Image.new("RGBA", source.size)
    draw = ImageDraw.Draw(overlay)
    for css_x in ticks(x, width, step):
        px = round(css_x * scale) - left
        draw.line((px, 0, px, source.height), fill=(174, 38, 38, 145))
        label = str(css_x)
        text_x = max(0, min(px + 3, source.width - draw.textlength(label) - 2))
        draw.text((text_x, 2), label, fill="#972727", stroke_width=1, stroke_fill="white")
    for css_y in ticks(y, height, step):
        py = round(css_y * scale) - top
        draw.line((0, py, source.width, py), fill=(41, 80, 160, 145))
        text_y = max(0, min(py + (14 if py < 12 else 2), source.height - 13))
        draw.text((2, text_y), str(css_y),
                  fill="#2950a0", stroke_width=1, stroke_fill="white")
    return Image.alpha_composite(source.convert("RGBA"), overlay).convert("RGB")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path, help="output PNG path")
    parser.add_argument("--scale", default=1.5, type=float, help="capture pixels per CSS pixel")
    parser.add_argument("--step", default=100, type=int, help="interval in CSS pixels")
    parser.add_argument("--crop", nargs=4, type=float, metavar=("X", "Y", "W", "H"))
    args = parser.parse_args()
    try:
        if args.capture.resolve() == args.output.resolve():
            raise ValueError("choose an output path distinct from the source capture")
        if args.step < 1:
            raise ValueError("step must be positive")
        scale = positive_scale(args.scale, "scale")
        crop = crop_box(args.crop, "grid.crop") if args.crop else None
        with Image.open(args.capture) as source:
            marked = draw_grid(source, scale, args.step, crop)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        marked.save(args.output, "PNG")
        print(args.output)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
