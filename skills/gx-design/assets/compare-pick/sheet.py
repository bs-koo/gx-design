"""Review every cropped capture before building a compare-pick page."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

from build import cut_image, fit_image, read_manifest


PAGE_HEIGHT = 1900
CELL_WIDTH = 560
GAP = 12
ROW_HEADER = 44
PADDING = 3


def item_rows(items):
    for item in items:
        options = item["options"]
        images_by_option = [{image["id"]: image for image in opt["images"]} for opt in options]
        image_ids = dict.fromkeys(image_id for images in images_by_option for image_id in images)
        for image_id in image_ids or {"(no captures)": None}:
            cells = []
            for option, images in zip(options, images_by_option):
                capture = images.get(image_id)
                thumbnail = None
                if capture:
                    with Image.open(capture["file"]) as original:
                        source = original.convert("RGB")
                    crop = cut_image(source, capture, f"{item['id']}/{option['id']}/{image_id}")
                    thumbnail = fit_image(crop, CELL_WIDTH - 2 * PADDING, 840)
                cells.append((option["id"], thumbnail))
            height = max((image.height + 2 * PADDING for _, image in cells if image), default=60)
            yield f"{item['id']} / {image_id}", cells, max(height, 60)


def draw_page(rows, output):
    columns = max(len(cells) for _, cells, _ in rows)
    width = GAP + columns * (CELL_WIDTH + GAP)
    height = GAP + sum(ROW_HEADER + cell_height + GAP for _, _, cell_height in rows)
    page = Image.new("RGB", (width, height), "#f2f4f7")
    draw = ImageDraw.Draw(page)
    y = GAP
    for title, cells, cell_height in rows:
        draw.text((GAP, y), title, fill="#21242b")
        for index, (option_id, image) in enumerate(cells):
            x = GAP + index * (CELL_WIDTH + GAP)
            draw.text((x, y + 20), option_id, fill="#21242b")
            top = y + ROW_HEADER
            draw.rectangle((x, top, x + CELL_WIDTH - 1, top + cell_height - 1),
                           fill="white", outline="#cdd3de")
            if image:
                page.paste(image, (x + PADDING, top + PADDING))
            else:
                draw.text((x + 8, top + 8), "No capture", fill="#44464d")
        y += ROW_HEADER + cell_height + GAP
    page.save(output, "PNG")
    print(output)


def write_sheet(items, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    captures = {
        image["file"] for item in items for option in item["options"] for image in option["images"]
    }
    page_number, height = 1, GAP
    rows = []

    def page_path(number):
        path = output if number == 1 else output.with_stem(f"{output.stem}-{number:02}")
        if path.resolve() in captures:
            raise ValueError("choose a sheet output path distinct from the source captures")
        return path

    for row in item_rows(items):
        row_height = ROW_HEADER + row[2] + GAP
        if rows and height + row_height > PAGE_HEIGHT:
            draw_page(rows, page_path(page_number))
            page_number += 1
            rows, height = [], GAP
        rows.append(row)
        height += row_height
    if rows:
        draw_page(rows, page_path(page_number))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="item manifest in JSON or YAML")
    parser.add_argument("image_dir", type=Path)
    parser.add_argument("output", type=Path, help="first output PNG path")
    parser.add_argument("--item", action="append", default=[], help="include only these item IDs")
    args = parser.parse_args()
    try:
        items = read_manifest(args.manifest, args.image_dir)["items"]
        if args.item:
            items = [item for item in items if item["id"] in args.item]
            if set(args.item).difference(item["id"] for item in items):
                raise ValueError("--item includes an unknown item ID")
        write_sheet(items, args.output)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
