"""Open one generated review on loopback and save its submitted choices."""

import argparse
import json
import os
import re
import secrets
import zlib
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock, Thread
from urllib.parse import urlsplit


def read_round(index):
    match = re.search(rb'<script\b[^>]*\bid="compare-pick-data"[^>]*>(.*?)</script\s*>', index, re.S)
    if match is None:
        raise ValueError("index.html is missing its compare-pick data. Run build.py first.")
    data = json.loads(match.group(1))
    options = {item["id"]: {option["id"] for option in item["options"]} for item in data["items"]}
    return data["roundId"], options


def valid_submission(data, round_id, options):
    if not isinstance(data, dict) or data.keys() != {"roundId", "choices"} or data["roundId"] != round_id:
        return False
    choices = data["choices"]
    if not isinstance(choices, dict) or not choices or not choices.keys() <= options.keys():
        return False
    for item_id, choice in choices.items():
        if not isinstance(choice, dict) or choice.keys() != {"pick", "memo"}:
            return False
        pick, memo = choice["pick"], choice["memo"]
        if pick is not None and (not isinstance(pick, str) or pick not in options[item_id]):
            return False
        if not isinstance(memo, str) or len(memo) > 200:
            return False
    return True


def save_submission(destination, data):
    pending = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as stream:
            pending = Path(stream.name)
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        pending.replace(destination)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def preferred_port(directory, round_id):
    """A port that stays the same for this round, so drafts kept by the browser outlive a restart."""
    return 49152 + zlib.crc32(f"{directory}\n{round_id}".encode("utf-8")) % 16384


class ReviewServer(ThreadingHTTPServer):
    # On Windows the default address reuse would let a second server share a port that is already serving.
    allow_reuse_address = os.name != "nt"


def create_server(directory, port=None, exit_on_submit=False):
    index = (directory / "index.html").read_bytes()
    round_id, options = read_round(index)
    full_path = directory / "full.json"
    prefix = f"/review/{secrets.token_urlsafe(16)}/"
    assets = {
        prefix: ("text/html; charset=utf-8", index),
        prefix + "index.html": ("text/html; charset=utf-8", index),
    }
    if full_path.is_file():
        assets[prefix + "full.json"] = ("application/json", full_path.read_bytes())
    destination = directory / "choices.json"
    write_lock = Lock()

    class ReviewHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            asset = assets.get(urlsplit(self.path).path)
            if self.headers.get("Host") != authority or asset is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self.respond(HTTPStatus.OK, *asset)

        def do_POST(self):
            if self.headers.get("Host") != authority or self.path != prefix + "choices":
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if self.headers.get("Origin") != origin or self.headers.get_content_type() != "application/json":
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= min(1_000_000, 1024 + 3000 * len(options)):
                    raise ValueError("Invalid submission length")
                data = json.loads(self.rfile.read(length))
                if not valid_submission(data, round_id, options):
                    raise ValueError("Invalid submission data")
            except (ValueError, RecursionError):
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            try:
                # The time is the server's, so a stale file can be told from the answer just sent.
                saved = dict(data, savedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                with write_lock:
                    save_submission(destination, saved)
            except OSError:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            self.respond(HTTPStatus.OK, "application/json", b'{"saved":true}')
            if exit_on_submit:
                # Stopped from another thread, after the page has its answer: shutdown waits for the serving loop.
                Thread(target=server.shutdown, daemon=True).start()

        def respond(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *_args):
            pass

    ports = [preferred_port(directory, round_id), 0] if port is None else [port]
    for candidate in ports:
        try:
            server = ReviewServer(("127.0.0.1", candidate), ReviewHandler)
            break
        except OSError:
            if candidate == ports[-1]:
                raise
    authority = f"127.0.0.1:{server.server_port}"
    origin = f"http://{authority}"
    return server, origin + prefix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path, help="directory containing generated index.html and full.json")
    parser.add_argument("--port", type=int,
                        help="loopback port (default: one that stays the same for this round, or a free one if it is taken)")
    parser.add_argument("--exit-on-submit", action="store_true",
                        help="stop once choices are saved and print their path, so whoever waits on this command "
                             "learns that the answer has arrived")
    args = parser.parse_args()
    directory = args.output_dir.resolve()
    try:
        server, url = create_server(directory, args.port, args.exit_on_submit)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")
    with server:
        print(url, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return
    # Serving only ends by itself after a saved submission.
    print(directory / "choices.json", flush=True)


if __name__ == "__main__":
    main()
