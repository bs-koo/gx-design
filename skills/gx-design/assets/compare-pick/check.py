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
TYPED_MEMO = "검색 버튼 간격을 조금 더 넓혀 주세요"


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


def expect_state(page, state):
    """The status line names its state in data-state, so checks do not depend on the wording."""
    expect(page.locator("#saved")).to_have_attribute("data-state", state)


def assert_no_overflow(page):
    dimensions = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    if dimensions[0] != dimensions[1]:
        raise AssertionError(f"Page has horizontal overflow: {dimensions}")


def check_skip_link(page):
    """The first Tab offers a way past the toolbar and the item list, straight to the comparisons."""
    page.keyboard.press("Tab")
    expect(page.locator("#skip")).to_be_focused()
    expect(page.locator("#skip")).to_be_in_viewport()
    page.keyboard.press("Enter")
    expect(page.locator("#list")).to_be_focused()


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


def assert_layout(page, items, width, view_only=False):
    expect(page.locator("#list > section")).to_have_count(len(items))
    if view_only:
        # A page that only shows the comparison must not look as if an answer were expected.
        expect(page.locator("#list button[data-pick], #list input[data-memo]")).to_have_count(0)
        expect(page.locator("#copy")).to_be_hidden()
        shown = re.findall(r"\d+", page.locator("#count").inner_text())
        if shown != [str(len(items))]:
            raise AssertionError(f"Expected only the number of comparisons, got {shown}")
    else:
        assert_pick_count(page, len(items), 0)
    if width >= 1240:
        expect(page.locator("#nav")).to_be_visible()
    else:
        expect(page.locator("#nav")).to_be_hidden()
    for item in items:
        section = item_section(page, item["id"])
        names = ".option > h3" if view_only else "button[data-pick]"
        expect(section.locator(names)).to_have_count(len(item["options"]))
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
    expect_state(page, "localIdle")
    pick.click()
    expect(pick).to_have_attribute("aria-pressed", "true")
    expect_state(page, "localSaved")
    assert_pick_count(page, len(items), 1)
    for variant in (candidate for candidate in item["options"] if candidate["id"] != option["id"]):
        column = section.locator(f'[data-option-id={json.dumps(variant["id"])}]')
        expect(column).to_have_class(re.compile(r"\bdimmed\b"))
    if page.locator("#nav").is_visible():
        expect(page.locator(f'#nav a[href="#item-{item["id"]}"] strong')).to_have_text(option["label"])
    left = section.locator(".left")
    expect(left).to_be_hidden()
    memo.focus()
    page.keyboard.insert_text("가" * 205)
    expect(memo).to_have_value("가" * 200)
    expect(left).to_be_visible()
    expect(left).to_have_attribute("data-left", "0")
    memo.fill(MEMO)
    expect(left).to_be_hidden()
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


def check_viewer(page, items, full_images, full_requests, can_pick=True):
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

    def whole_capture(variant, picture):
        return full_images.get(picture.get("fullKey", f'{item["id"]}/{variant["id"]}/{picture["id"]}'))

    def source(variant, picture, whole=None):
        # A cropped picture opens enlarged as cropped; a whole capture opens in full detail.
        if whole is None:
            whole = "region" not in picture
        return (whole and whole_capture(variant, picture)) or picture["thumbnail"]

    def assert_viewing(variant, picture, whole=None):
        expect(page.locator("#vimg")).to_have_attribute("alt", f'{picture["caption"]} {variant["label"]}')
        wait_for_image(page, source(variant, picture, whole))

    def check_scope(variant, picture):
        scope = page.locator("#vscope")
        outline = page.locator("#vregion")
        expect(outline).to_be_hidden()
        if "region" not in picture or not whole_capture(variant, picture):
            expect(scope).to_be_hidden()
            return
        scope.click()
        assert_viewing(variant, picture, whole=True)
        expect(outline).to_be_visible()
        frame, marked = page.locator("#vimg").bounding_box(), outline.bounding_box()
        expected = [
            frame["x"] + picture["region"][0] * frame["width"],
            frame["y"] + picture["region"][1] * frame["height"],
            picture["region"][2] * frame["width"],
            picture["region"][3] * frame["height"],
        ]
        actual = [marked["x"], marked["y"], marked["width"], marked["height"]]
        if any(abs(a - b) > 3 for a, b in zip(actual, expected)):
            raise AssertionError(f"Crop outline is misplaced: {actual} instead of {expected}")
        scope.click()
        assert_viewing(variant, picture, whole=False)
        expect(outline).to_be_hidden()

    shot.click()
    expect(page.locator("#view")).to_be_visible()
    assert_viewing(option, image)
    check_scope(option, image)
    viewer_pick = page.locator("#vpick")
    if can_pick:
        chosen = pick_button(item_section(page, item["id"]), option["id"])
        expect(viewer_pick).to_have_attribute("aria-pressed", "false")
        viewer_pick.click()
        expect(viewer_pick).to_have_attribute("aria-pressed", "true")
        expect(chosen).to_have_attribute("aria-pressed", "true")
        viewer_pick.click()
        expect(chosen).to_have_attribute("aria-pressed", "false")
    else:
        expect(viewer_pick).to_be_hidden()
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
        check_scope(option, option["images"][1])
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
        view_only = data.get("viewOnly") is True
        expect(page.locator("#submit")).to_be_hidden()
        assert_layout(page, data["items"], width, view_only)
        check_skip_link(page)
        thumbnails = verify_thumbnails(page)
        if screenshot_dir:
            page.screenshot(path=screenshot_dir / f"compare-{width}.png", full_page=True)
        if view_only:
            expect_state(page, "viewOnly")
        else:
            check_choices(page, context, url, data["items"], check_clipboard=(width == VIEWPORTS[0][0]))
        if width == VIEWPORTS[-1][0]:
            page.route("**/full.json", lambda route: route.fulfill(status=404, body=""))
            full_images = {}
        viewer = check_viewer(page, data["items"], full_images, full_requests, can_pick=not view_only)
        if page_errors:
            raise AssertionError(f"Uncaught page errors: {page_errors}")
        return {
            "width": width,
            "theme": theme,
            "overflow": 0,
            "thumbnails": thumbnails,
            **({"mode": "view"} if view_only else {"choices": "passed"}),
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
                    choices_file = temp_dir / "choices.json"
                    expect_state(page, "serverIdle")
                    if len(data["items"]) > 1:
                        # Unpicked items are named first; the same press again sends them as they are.
                        first = data["items"][0]
                        pick_button(item_section(page, first["id"]), first["options"][0]["id"]).click()
                        expect_state(page, "serverDraft")
                        page.locator("#submit").click()
                        expect_state(page, "serverIncomplete")
                        if choices_file.exists():
                            raise AssertionError("Unpicked items were sent without a second confirmation")
                        page.locator("#submit").click()
                        expect_state(page, "serverSaved")
                        partial = json.loads(choices_file.read_text(encoding="utf-8"))["choices"]
                        if partial[data["items"][1]["id"]] != {"pick": None, "memo": ""}:
                            raise AssertionError("Unpicked item must be sent as not chosen")
                        choices_file.unlink()
                        pick_button(item_section(page, first["id"]), first["options"][0]["id"]).click()
                        expect_state(page, "serverResend")
                    expected = {}
                    for index, item in enumerate(data["items"]):
                        section = item_section(page, item["id"])
                        pick = item["options"][0]["id"]
                        memo = MEMO if index == 0 else ""
                        pick_button(section, pick).click()
                        if memo:
                            section.locator("input[data-memo]").fill(memo)
                        expected[item["id"]] = {"pick": pick, "memo": memo}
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
                    expect_state(page, "serverSaved")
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
                const writes = [];
                let listener;
                let collectionName;
                const emit = () => queueMicrotask(() => listener?.({
                    docs: [...values].map(([id, value]) => ({id, data: () => value})),
                    metadata: {fromCache: false}
                }));
                const set = (id, value) => { values.set(id, value); emit(); };
                window.mockChoices = {
                    get: id => values.get(id), set, writes,
                    subscribed: () => !!listener, collection: () => collectionName
                };
                window.claude = {
                    use: async capability => {
                        if (capability !== "db") throw new Error("Expected db capability");
                        return {collection: name => {
                            collectionName = name;
                            return {
                                doc: id => ({set: value => new Promise(done => setTimeout(() => {
                                    writes.push([id, value]);
                                    set(id, value);
                                    done();
                                }, 80))}),
                                onSnapshot: callback => { listener = callback; emit(); }
                            };
                        }};
                    }
                };
            })();"""
        )
        data = get_data(page, url)
        page.wait_for_function("window.mockChoices.subscribed()")
        collection = page.evaluate("window.mockChoices.collection()")
        if collection != f'rounds/{data["roundId"]}/choices':
            raise AssertionError(f"Choices must be kept under this round's own path, not {collection!r}")
        expect_state(page, "claudeIdle")
        item = data["items"][0]
        section = item_section(page, item["id"])
        pick = item["options"][0]["id"]
        pick_button(section, pick).click()
        page.wait_for_function(
            "({id, pick}) => window.mockChoices.get(id)?.pick === pick", arg={"id": item["id"], "pick": pick}
        )
        expect_state(page, "claudeSaved")
        memo = section.locator("input[data-memo]")
        memo.click()
        page.keyboard.type(TYPED_MEMO, delay=15)
        expect_state(page, "claudeSaving")
        page.wait_for_function(
            "({id, memo}) => window.mockChoices.get(id)?.memo === memo", arg={"id": item["id"], "memo": TYPED_MEMO}
        )
        expect_state(page, "claudeSaved")
        memo_writes = page.evaluate("window.mockChoices.writes.filter(([, value]) => value.memo).length")
        if memo_writes > 2:
            raise AssertionError(f"Typing one memo wrote to the store {memo_writes} times; write once per pause")
        remote_pick = item["options"][1]["id"]
        page.evaluate(
            "({id, pick, memo}) => window.mockChoices.set(id, {pick, memo})",
            {"id": item["id"], "pick": remote_pick, "memo": "다른 검토자가 남긴 메모"},
        )
        expect(pick_button(section, remote_pick)).to_have_attribute("aria-pressed", "true")
        expect(memo).to_have_value("다른 검토자가 남긴 메모")
    finally:
        page.close()


def check_claude_unreachable(browser, url):
    """A store that never answers must not be reported as saved, and must catch up once it answers."""
    page = browser.new_page()
    try:
        clock = getattr(page, "clock", None)
        if clock:
            clock.install()
        page.add_init_script(
            """(() => {
                const writes = [];
                let listener;
                window.mockChoices = {
                    writes,
                    answer: () => listener({docs: [], metadata: {fromCache: false}})
                };
                window.claude = {use: async () => ({collection: () => ({
                    doc: id => ({set: async value => { writes.push([id, value]); }}),
                    onSnapshot: callback => { listener = callback; }
                })})};
            })();"""
        )
        data = get_data(page, url)
        expect_state(page, "claudeConnecting")
        item = data["items"][0]
        pick_button(item_section(page, item["id"]), item["options"][0]["id"]).click()
        expect_state(page, "claudeConnecting")
        if clock:
            clock.fast_forward(10_000)
        else:
            page.wait_for_timeout(10_200)
        expect_state(page, "claudeSlow")
        if page.evaluate("window.mockChoices.writes.length"):
            raise AssertionError("Choices were written before the store answered")
        page.evaluate("window.mockChoices.answer()")
        page.wait_for_function("window.mockChoices.writes.length === 1")
        expect_state(page, "claudeSaved")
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
                if result.get("mode") == "view":
                    # Nothing is picked on this page, so there is no answer to send or store.
                    return
                check_local_submission(browser, args.directory)
                check_claude_storage(browser, url)
                check_claude_unreachable(browser, url)
                print(json.dumps({
                    "local_submission": "passed",
                    "claude_storage_mock": "passed",
                    "claude_unreachable_mock": "passed",
                }))
    except (AssertionError, Error) as error:
        parser.exit(1, f"Compare page verification failed\n{error}\n")


if __name__ == "__main__":
    main()
