"""Capture a page at a fixed size and scale, so every version is taken under the same conditions."""

import argparse
import json
import math
from pathlib import Path

try:
    from playwright.sync_api import Error, sync_playwright
except ImportError:
    raise SystemExit("Install Playwright with: python -m pip install playwright")


def launch_browser(playwright, channel):
    if channel is not None:
        return playwright.chromium.launch(channel=channel)
    for candidate in (None, "chrome", "msedge"):
        try:
            return playwright.chromium.launch(channel=candidate)
        except Error:
            continue
    raise Error("No supported browser found. Run: python -m playwright install chromium")


def crop_around(element, pad, limit):
    """The manifest crop for an element: whole CSS pixels, widened by pad, kept inside the capture."""
    right, bottom = element["x"] + element["width"], element["y"] + element["height"]
    if element["x"] < 0 or element["y"] < 0 or right > limit[0] + 0.5 or bottom > limit[1] + 0.5:
        raise ValueError("it reaches past the captured area; use --full-page or a larger --width or --height")
    left, top = max(0, math.floor(element["x"] - pad)), max(0, math.floor(element["y"] - pad))
    return [left, top, min(limit[0], math.ceil(right + pad)) - left, min(limit[1], math.ceil(bottom + pad)) - top]


def locate(page, selector, pad, limit):
    found = page.locator(selector)
    count = found.count()
    if count != 1:
        raise Error(f"--box {selector} matches {count or 'no'} element{'s' if count > 1 else ''}; name exactly one")
    element = found.bounding_box()
    if element is None:
        raise Error(f"--box {selector} is not visible")
    try:
        return crop_around(element, pad, limit)
    except ValueError as error:
        raise Error(f"--box {selector}: {error}") from error


def take(browser, shot, width, height, scale, delay, hide, full_page, pad):
    context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale)
    try:
        page = context.new_page()
        response = page.goto(shot["url"], wait_until="load")
        if response is not None and not response.ok:
            raise Error(f"{shot['url']} answered HTTP {response.status}")
        if shot["wait_for"]:
            page.wait_for_selector(shot["wait_for"], state="visible")
        page.evaluate("document.fonts.ready")
        if hide:
            # Hidden, not removed: the layout stays put, so this capture still lines up with the others.
            page.add_style_tag(content=", ".join(hide) + " { visibility: hidden !important; }")
        if delay:
            page.wait_for_timeout(delay)
        limit = (width, height)
        if full_page:
            limit = tuple(page.evaluate(
                "[document.documentElement.scrollWidth, document.documentElement.scrollHeight]"))
        # Measured before the picture is taken, so a wrong selector leaves no capture behind.
        crops = [{"box": selector, "crop": locate(page, selector, pad, limit)} for selector in shot["boxes"]]
        shot["output"].parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot["output"]), full_page=full_page, animations="disabled")
        return crops
    finally:
        context.close()


def capture(shots, width=1600, height=1000, scale=1.5, delay=0, hide=(), full_page=False, pad=0, channel=None):
    """Yield each shot with its crops. One browser takes them all: closing it can take longer than every capture."""
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, channel)
        try:
            for shot in shots:
                yield shot, take(browser, shot, width, height, scale, delay, hide, full_page, pad)
        finally:
            browser.close()


def read_shots(path, wait_for=None, boxes=()):
    """The listed captures. Size, scale and hidden elements stay on the command line, so all shots share them."""
    listed = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(listed, list) or not listed:
        raise ValueError("list at least one capture")
    shots = []
    for position, entry in enumerate(listed, 1):
        where = f"capture {position}"
        if not isinstance(entry, dict) or not all(
                isinstance(entry.get(key), str) and entry[key] for key in ("url", "output")):
            raise ValueError(f"{where}: give url and output as text")
        unknown = entry.keys() - {"url", "output", "waitFor", "boxes"}
        if unknown:
            raise ValueError(f"{where}: unknown setting {', '.join(sorted(unknown))}")
        own_boxes = entry.get("boxes", list(boxes))
        if not isinstance(own_boxes, list) or not all(isinstance(selector, str) for selector in own_boxes):
            raise ValueError(f"{where}: boxes must be an array of selectors")
        output = Path(entry["output"])
        if output.suffix.lower() != ".png":
            raise ValueError(f"{where}: save the capture as a .png file")
        if any(shot["output"] == output for shot in shots):
            raise ValueError(f"{where}: same output as an earlier capture ({output})")
        shots.append({"url": entry["url"], "output": output, "wait_for": entry.get("waitFor", wait_for),
                      "boxes": own_boxes})
    return shots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", nargs="?", help="address of the page to capture")
    parser.add_argument("output", nargs="?", type=Path, help="PNG file to write")
    parser.add_argument("--shots", type=Path, metavar="JSON",
                        help="take several captures with one browser: an array of {url, output, waitFor?, boxes?}")
    parser.add_argument("--width", type=int, default=1600, help="viewport width in CSS pixels")
    parser.add_argument("--height", type=int, default=1000, help="viewport height in CSS pixels")
    parser.add_argument("--scale", type=float, default=1.5, help="capture pixels per CSS pixel")
    parser.add_argument("--wait-for", metavar="CSS", help="wait until this element is visible")
    parser.add_argument("--delay", type=int, default=0, metavar="MS", help="extra wait before capturing")
    parser.add_argument("--hide", action="append", default=[], metavar="CSS",
                        help="blank out matching elements such as names; repeat for more")
    parser.add_argument("--full-page", action="store_true", help="capture the whole scrolling page")
    parser.add_argument("--box", action="append", default=[], metavar="CSS",
                        help="print where this one element sits, as a manifest crop in CSS pixels; repeat for more")
    parser.add_argument("--pad", type=int, default=0, metavar="PX",
                        help="CSS pixels of surroundings to keep around each --box")
    parser.add_argument("--channel", choices=("chrome", "msedge"), help="choose an installed browser")
    args = parser.parse_args()
    if bool(args.shots) == bool(args.url) or bool(args.url) != bool(args.output):
        parser.error("give a url and an output file, or --shots with a list of them")
    if args.output and args.output.suffix.lower() != ".png":
        parser.error("save the capture as a .png file")
    if min(args.width, args.height) < 1 or not 0 < args.scale <= 8 or min(args.delay, args.pad) < 0:
        parser.error("use a positive size, a scale between 0 and 8, and a delay and padding of 0 or more")
    try:
        shots = read_shots(args.shots, args.wait_for, args.box) if args.shots else [
            {"url": args.url, "output": args.output, "wait_for": args.wait_for, "boxes": args.box}]
    except (OSError, ValueError) as error:
        parser.error(f"{args.shots}: {error}")
    try:
        for shot, crops in capture(shots, args.width, args.height, args.scale, args.delay, args.hide,
                                   args.full_page, args.pad, args.channel):
            # Said as soon as each one is on disk, so nobody waits for the browser to close.
            print(f"{shot['output']} {args.width}x{args.height} CSS px at scale {args.scale:g}", flush=True)
            for crop in crops:
                print(json.dumps(crop, ensure_ascii=False), flush=True)
    except (Error, OSError) as error:
        parser.exit(1, f"Capture failed\n{error}\n")


if __name__ == "__main__":
    main()
