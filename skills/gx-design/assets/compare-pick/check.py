"""Verify a generated compare-pick page in headless Chromium."""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

try:
    from playwright.sync_api import Error, expect, sync_playwright
except ImportError:
    raise SystemExit("Install Playwright with: python -m pip install playwright")


VIEWPORTS = ((1536, 860), (720, 900), (400, 800))
MEMO = "검토 의견을 확인해 주세요."


@contextmanager
def static_preview(directory):
    class PreviewHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def do_GET(self):
            if self.path in ("/index.html", "/full.json"):
                super().do_GET()
            else:
                self.send_error(404)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/index.html"
        finally:
            server.shutdown()
            thread.join()


def get_data(page, url):
    response = page.goto(url, wait_until="domcontentloaded")
    if response is None or not response.ok:
        raise AssertionError(f"Unable to open compare page: {url}")
    return page.locator("#compare-pick-data").evaluate("(node) => JSON.parse(node.textContent)")


def item_section(page, item_id):
    return page.locator(f"#list > section[data-id={json.dumps(item_id)}]")


def pick_button(section, option_id):
    return section.locator(f"button[data-pick={json.dumps(option_id)}]")


def assert_no_overflow(page):
    dimensions = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    if dimensions[0] != dimensions[1]:
        raise AssertionError(f"Page has horizontal overflow: {dimensions}")


def assert_pick_count(page, total, selected):
    text = page.locator("#count").inner_text()
    shown = sorted(int(value) for value in re.findall(r"\d+", text))
    if shown != sorted((total, selected)):
        raise AssertionError(f"Expected {selected} of {total} selected, got {text!r}")


def verify_thumbnails(page):
    return page.locator("#list .shot img").evaluate_all(
        """async (images) => {
            for (const image of images) image.loading = "eager";
            await Promise.all(images.map(async (image) => {
                try {
                    await image.decode();
                    if (image.naturalWidth > 0) return;
                } catch {}
                throw new Error("Unable to load thumbnail: " + image.alt);
            }));
            return images.length;
        }"""
    )


def assert_layout(page, items, width):
    expect(page.locator("#list > section")).to_have_count(len(items))
    assert_pick_count(page, len(items), 0)
    if width >= 1240:
        expect(page.locator("#nav")).to_be_visible()
    else:
        expect(page.locator("#nav")).to_be_hidden()
    for item in items:
        section = item_section(page, item["id"])
        expect(section.locator("button[data-pick]")).to_have_count(len(item["options"]))
        for option in item["options"]:
            if not option["images"]:
                column = section.locator(f'[data-option-id={json.dumps(option["id"])}]')
                expect(column.locator(".no-image").first).to_be_visible()
        expected = len(item["options"]) if width >= 900 and item["layout"] != "stack" else 1
        columns = section.locator(".options").evaluate(
            "(node) => getComputedStyle(node).gridTemplateColumns.split(' ').length"
        )
        if columns != expected:
            raise AssertionError(f"{item['id']} has {columns} columns at {width}px; expected {expected}")
    assert_no_overflow(page)


def check_choices(page, context, url, items, check_clipboard):
    item = items[0]
    section = item_section(page, item["id"])
    option = item["options"][1]
    pick = pick_button(section, option["id"])
    memo = section.locator("input[data-memo]")
    expect(pick).to_have_attribute("aria-pressed", "false")
    pick.click()
    expect(pick).to_have_attribute("aria-pressed", "true")
    assert_pick_count(page, len(items), 1)
    for variant in (candidate for candidate in item["options"] if candidate["id"] != option["id"]):
        column = section.locator(f'[data-option-id={json.dumps(variant["id"])}]')
        expect(column).to_have_class(re.compile(r"\bdimmed\b"))
    if page.locator("#nav").is_visible():
        expect(page.locator(f'#nav a[href="#item-{item["id"]}"] strong')).to_have_text(option["label"])
    memo.focus()
    page.keyboard.insert_text("가" * 205)
    expect(memo).to_have_value("가" * 200)
    memo.fill(MEMO)
    page.reload(wait_until="domcontentloaded")
    expect(pick).to_have_attribute("aria-pressed", "true")
    expect(memo).to_have_value(MEMO)

    if check_clipboard:
        status = page.locator("#saved")
        previous_status = status.inner_text()
        page.locator("#copy").click()
        expect(status).not_to_have_text(previous_status)
        copied = page.evaluate("navigator.clipboard.readText()")
        for part in (item["title"], item["id"], option["label"], MEMO):
            if part not in copied:
                raise AssertionError(f"Clipboard result is missing: {part}")

    other = context.new_page()
    try:
        get_data(other, url)
        other_item = item_section(other, item["id"])
        other_memo = other_item.locator("input[data-memo]")
        expect(pick_button(other_item, option["id"])).to_have_attribute("aria-pressed", "true")
        other_memo.fill("다른 탭에서 수정")
        expect(memo).to_have_value("다른 탭에서 수정")
        pick.click()
        expect(pick).to_have_attribute("aria-pressed", "false")
        expect(pick_button(other_item, option["id"])).to_have_attribute("aria-pressed", "false")
        assert_pick_count(page, len(items), 0)
    finally:
        other.close()


def image_group(items):
    candidates = []
    for item in items:
        by_image = {}
        for option in item["options"]:
            for image in option["images"]:
                by_image.setdefault(image["id"], []).append((option, image))
        for group in by_image.values():
            candidates.append((item, group))
    return max(
        candidates,
        key=lambda result: (len(result[1]), len(result[1][0][0]["images"])),
        default=None,
    )


def wait_for_image(page, source):
    page.wait_for_function(
        """(source) => {
            const image = document.querySelector("#vimg");
            return image?.getAttribute("src") === source && image.complete && image.naturalWidth > 0;
        }""",
        arg=source,
    )


def check_viewer(page, items, full_images, full_requests):
    target = image_group(items)
    if target is None:
        return "no images"
    if full_requests:
        raise AssertionError("Full images were requested before opening the viewer")
    item, group = target
    option, image = group[0]
    shot = item_section(page, item["id"]).locator(
        f'[data-option-id={json.dumps(option["id"])}] [data-image-id={json.dumps(image["id"])}]'
    )

    def source(variant, picture):
        key = picture.get("fullKey", f'{item["id"]}/{variant["id"]}/{picture["id"]}')
        return full_images.get(key, picture["thumbnail"])

    def assert_viewing(variant, picture):
        expect(page.locator("#vimg")).to_have_attribute("alt", f'{picture["caption"]} {variant["label"]}')
        wait_for_image(page, source(variant, picture))

    shot.click()
    expect(page.locator("#view")).to_be_visible()
    assert_viewing(option, image)
    if full_images and len(full_requests) != 1:
        raise AssertionError("Viewer should request the full image manifest once")
    assert_no_overflow(page)
    if len(group) >= 2:
        next_option, next_image = group[1]
        next_toggle = page.locator("#vopts").locator(
            f'button[data-option={json.dumps(next_option["id"])}]'
        )
        initial_toggle = page.locator("#vopts").locator(
            f'button[data-option={json.dumps(option["id"])}]'
        )
        page.keyboard.press("ArrowRight")
        expect(next_toggle).to_have_attribute("aria-pressed", "true")
        assert_viewing(next_option, next_image)
        page.keyboard.press("ArrowLeft")
        expect(initial_toggle).to_have_attribute("aria-pressed", "true")
        page.locator("#vimage").click()
        expect(next_toggle).to_have_attribute("aria-pressed", "true")
        initial_toggle.click()
        expect(initial_toggle).to_have_attribute("aria-pressed", "true")
        assert_viewing(option, image)

    if len(option["images"]) > 1 and option["images"][0]["id"] == image["id"]:
        page.locator("#vnext").click()
        assert_viewing(option, option["images"][1])
        page.locator("#vprev").click()
        assert_viewing(option, image)

    page.keyboard.press("Escape")
    expect(page.locator("#view")).to_be_hidden()
    expect(shot).to_be_focused()
    return "passed"


def check_width(browser, url, width, height, full_images, screenshot_dir):
    theme = "dark" if width == VIEWPORTS[-1][0] else "light"
    context = browser.new_context(
        viewport={"width": width, "height": height},
        color_scheme=theme,
        permissions=["clipboard-read", "clipboard-write"],
    )
    try:
        page = context.new_page()
        page.set_default_timeout(5000)
        page_errors = []
        full_requests = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "request",
            lambda request: full_requests.append(request.url) if request.url.endswith("/full.json") else None,
        )
        data = get_data(page, url)
        expect(page.locator("#submit")).to_be_hidden()
        assert_layout(page, data["items"], width)
        thumbnails = verify_thumbnails(page)
        if screenshot_dir:
            page.screenshot(path=screenshot_dir / f"compare-{width}.png", full_page=True)
        check_choices(page, context, url, data["items"], check_clipboard=(width == VIEWPORTS[0][0]))
        if width == VIEWPORTS[-1][0]:
            page.route("**/full.json", lambda route: route.fulfill(status=404, body=""))
            full_images = {}
        viewer = check_viewer(page, data["items"], full_images, full_requests)
        if page_errors:
            raise AssertionError(f"Uncaught page errors: {page_errors}")
        return {
            "width": width,
            "theme": theme,
            "overflow": 0,
            "thumbnails": thumbnails,
            "choices": "passed",
            "viewer": viewer,
        }
    finally:
        context.close()


def check_local_submission(browser, directory):
    with tempfile.TemporaryDirectory(prefix="compare-pick-check-") as temp_name:
        temp_dir = Path(temp_name)
        for name in ("index.html", "full.json"):
            if (directory / name).is_file():
                shutil.copyfile(directory / name, temp_dir / name)
        serve = Path(__file__).with_name("serve.py")
        with subprocess.Popen(
            [sys.executable, "-u", str(serve), str(temp_dir), "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        ) as server:
            try:
                url = server.stdout.readline().strip()
                if not url.startswith("http://127.0.0.1:"):
                    raise AssertionError(f"Local compare server failed to start: {url}")
                page = browser.new_page()
                try:
                    data = get_data(page, url)
                    expected = {}
                    for index, item in enumerate(data["items"]):
                        section = item_section(page, item["id"])
                        pick = item["options"][0]["id"]
                        memo = MEMO if index == 0 else ""
                        pick_button(section, pick).click()
                        if memo:
                            section.locator("input[data-memo]").fill(memo)
                        expected[item["id"]] = {"pick": pick, "memo": memo}
                    choices_file = temp_dir / "choices.json"
                    if choices_file.exists():
                        raise AssertionError("Local submission was written before confirmation")
                    status = page.locator("#saved")
                    previous_status = status.inner_text()
                    with page.expect_response(
                        lambda response: response.url.endswith("/choices") and response.request.method == "POST"
                    ) as response_info:
                        page.locator("#submit").click()
                    response = response_info.value
                    if not response.ok:
                        raise AssertionError(f"Local submission returned HTTP {response.status}: {response.text()}")
                    expect(status).not_to_have_text(previous_status)
                    submitted = json.loads(choices_file.read_text(encoding="utf-8"))
                    if submitted.get("roundId") != data["roundId"] or submitted.get("choices") != expected:
                        raise AssertionError("Submitted file did not match choices and memo in the browser")
                finally:
                    page.close()
            finally:
                if server.poll() is None:
                    server.terminate()


def check_claude_storage(browser, url):
    page = browser.new_page()
    try:
        page.add_init_script(
            """(() => {
                const values = new Map();
                let listener;
                const emit = () => queueMicrotask(() => listener?.({
                    docs: [...values].map(([id, value]) => ({id, data: () => value})),
                    metadata: {fromCache: false}
                }));
                const set = (id, value) => { values.set(id, value); emit(); };
                window.mockChoices = {get: id => values.get(id), set, subscribed: () => !!listener};
                window.claude = {
                    use: async capability => {
                        if (capability !== "db") throw new Error("Expected db capability");
                        return {collection: name => {
                            if (name !== "choices") throw new Error("Expected choices collection");
                            return {
                                doc: id => ({set: async value => set(id, value)}),
                                onSnapshot: callback => { listener = callback; emit(); }
                            };
                        }};
                    }
                };
            })();"""
        )
        data = get_data(page, url)
        page.wait_for_function("window.mockChoices.subscribed()")
        item = data["items"][0]
        section = item_section(page, item["id"])
        pick = item["options"][0]["id"]
        pick_button(section, pick).click()
        memo = section.locator("input[data-memo]")
        memo.fill(MEMO)
        page.wait_for_function(
            """({id, pick, memo}) => {
                const choice = window.mockChoices.get(id);
                return choice?.pick === pick && choice?.memo === memo;
            }""",
            arg={"id": item["id"], "pick": pick, "memo": MEMO},
        )
        remote_pick = item["options"][1]["id"]
        page.evaluate(
            "({id, pick, memo}) => window.mockChoices.set(id, {pick, memo})",
            {"id": item["id"], "pick": remote_pick, "memo": "다른 검토자가 남긴 메모"},
        )
        expect(pick_button(section, remote_pick)).to_have_attribute("aria-pressed", "true")
        expect(memo).to_have_value("다른 검토자가 남긴 메모")
    finally:
        page.close()


def launch_browser(playwright, channel):
    if channel is not None:
        return playwright.chromium.launch(channel=channel)
    for candidate in (None, "chrome", "msedge"):
        try:
            return playwright.chromium.launch(channel=candidate)
        except Error:
            continue
    raise AssertionError("No supported browser found. Run: python -m playwright install chromium")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Folder containing the generated index.html")
    parser.add_argument("--channel", choices=("chrome", "msedge"), help="Choose an installed browser")
    parser.add_argument("--screenshots", type=Path, help="Save a screenshot at each tested width")
    args = parser.parse_args()
    if not (args.directory / "index.html").is_file():
        parser.error(f"Missing index.html in {args.directory}")
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    manifest = args.directory / "full.json"
    full_images = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else {}

    try:
        with sync_playwright() as playwright, static_preview(args.directory) as url:
            with launch_browser(playwright, args.channel) as browser:
                for width, height in VIEWPORTS:
                    try:
                        result = check_width(browser, url, width, height, full_images, args.screenshots)
                    except (AssertionError, Error) as error:
                        raise AssertionError(f"{width}px\n{error}") from error
                    print(json.dumps(result, ensure_ascii=False), flush=True)
                check_local_submission(browser, args.directory)
                check_claude_storage(browser, url)
                print(json.dumps({"local_submission": "passed", "claude_storage_mock": "passed"}))
    except (AssertionError, Error) as error:
        parser.exit(1, f"Compare page verification failed\n{error}\n")


if __name__ == "__main__":
    main()
