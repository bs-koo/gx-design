"""Capture a page at a fixed size and scale, so every version is taken under the same conditions."""

import argparse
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


def capture(url, output, width, height, scale, wait_for=None, delay=0, hide=(), full_page=False, channel=None):
    with sync_playwright() as playwright:
        browser = launch_browser(playwright, channel)
        try:
            context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=scale)
            page = context.new_page()
            response = page.goto(url, wait_until="load")
            if response is not None and not response.ok:
                raise Error(f"{url} answered HTTP {response.status}")
            if wait_for:
                page.wait_for_selector(wait_for, state="visible")
            page.evaluate("document.fonts.ready")
            if hide:
                # Hidden, not removed: the layout stays put, so this capture still lines up with the others.
                page.add_style_tag(content=", ".join(hide) + " { visibility: hidden !important; }")
            if delay:
                page.wait_for_timeout(delay)
            output.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output), full_page=full_page, animations="disabled")
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="address of the page to capture")
    parser.add_argument("output", type=Path, help="PNG file to write")
    parser.add_argument("--width", type=int, default=1600, help="viewport width in CSS pixels")
    parser.add_argument("--height", type=int, default=1000, help="viewport height in CSS pixels")
    parser.add_argument("--scale", type=float, default=1.5, help="capture pixels per CSS pixel")
    parser.add_argument("--wait-for", metavar="CSS", help="wait until this element is visible")
    parser.add_argument("--delay", type=int, default=0, metavar="MS", help="extra wait before capturing")
    parser.add_argument("--hide", action="append", default=[], metavar="CSS",
                        help="blank out matching elements such as names; repeat for more")
    parser.add_argument("--full-page", action="store_true", help="capture the whole scrolling page")
    parser.add_argument("--channel", choices=("chrome", "msedge"), help="choose an installed browser")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("save the capture as a .png file")
    if min(args.width, args.height) < 1 or not 0 < args.scale <= 8 or args.delay < 0:
        parser.error("use a positive size, a scale between 0 and 8, and a delay of 0 or more")
    try:
        capture(args.url, args.output, args.width, args.height, args.scale,
                args.wait_for, args.delay, args.hide, args.full_page, args.channel)
    except (Error, OSError) as error:
        parser.exit(1, f"Capture failed\n{error}\n")
    print(f"{args.output} {args.width}x{args.height} CSS px at scale {args.scale:g}")


if __name__ == "__main__":
    main()
