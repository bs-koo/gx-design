"""compare-pick local server: only the opened review may submit, and drafts survive a restart."""
import http.client
import importlib.util
from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "skills/gx-design/assets/compare-pick"
ROUND = {
    "title": "화면 비교",
    "roundId": "round-1",
    "items": [
        {
            "id": "CH-01",
            "title": "검색 입력 칸",
            "screen": "목록 화면",
            "layout": "columns",
            "options": [
                {"id": "before", "label": "이전", "description": "좁은 검색 칸", "images": []},
                {"id": "after", "label": "이후", "description": "넓은 검색 칸", "images": []},
            ],
        }
    ],
}


def load_serve():
    spec = importlib.util.spec_from_file_location("compare_pick_serve", TOOLS / "serve.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_round(directory):
    page = '<!doctype html><script type="application/json" id="compare-pick-data">%s</script>' % json.dumps(ROUND)
    (directory / "index.html").write_text(page, encoding="utf-8")


@contextmanager
def running(serve, directory, **options):
    server, url = serve.create_server(directory, **options)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield urlsplit(url)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request(url, method, path, body=None, headers=None, host=None):
    connection = http.client.HTTPConnection(url.hostname, url.port, timeout=10)
    try:
        connection.putrequest(method, path, skip_host=True)
        connection.putheader("Host", host or url.netloc)
        payload = json.dumps(body).encode("utf-8") if body is not None else b""
        for name, value in (headers or {}).items():
            connection.putheader(name, value)
        if body is not None:
            connection.putheader("Content-Length", str(len(payload)))
        connection.endheaders(payload)
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


def submit(url, body, origin=None):
    headers = {"Content-Type": "application/json", "Origin": origin or "http://" + url.netloc}
    return request(url, "POST", url.path + "choices", body, headers)


class ReviewServerTests(unittest.TestCase):
    def setUp(self):
        self.serve = load_serve()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        write_round(self.directory)
        self.choices = self.directory / "choices.json"

    def test_page_is_served_only_under_its_private_path(self):
        with running(self.serve, self.directory) as url:
            self.assertEqual(request(url, "GET", url.path), 200)
            self.assertEqual(request(url, "GET", "/"), 404)
            self.assertEqual(request(url, "GET", "/review/guessed-token/"), 404)

    def test_request_addressed_to_another_host_name_is_refused(self):
        with running(self.serve, self.directory) as url:
            self.assertEqual(request(url, "GET", url.path, host="localhost:%d" % url.port), 404)

    def test_submission_from_another_site_is_refused(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        with running(self.serve, self.directory) as url:
            self.assertEqual(submit(url, body, origin="http://evil.example"), 403)
        self.assertFalse(self.choices.exists())

    def test_submission_for_another_round_is_refused(self):
        body = {"roundId": "round-0", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        with running(self.serve, self.directory) as url:
            self.assertEqual(submit(url, body), 400)
        self.assertFalse(self.choices.exists())

    def test_submission_naming_an_unknown_option_is_refused(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "third", "memo": ""}}}
        with running(self.serve, self.directory) as url:
            self.assertEqual(submit(url, body), 400)
        self.assertFalse(self.choices.exists())

    def test_accepted_submission_is_saved_as_sent(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": None, "memo": "간격을 넓혀 주세요"}}}
        with running(self.serve, self.directory) as url:
            self.assertEqual(submit(url, body), 200)
        saved = json.loads(self.choices.read_text(encoding="utf-8"))
        self.assertEqual({key: saved[key] for key in ("roundId", "choices")}, body)

    def test_saved_file_records_when_it_was_sent(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        before = datetime.now(timezone.utc) - timedelta(seconds=2)
        with running(self.serve, self.directory) as url:
            submit(url, body)
        sent = datetime.fromisoformat(json.loads(self.choices.read_text(encoding="utf-8"))["savedAt"])
        self.assertIsNotNone(sent.tzinfo, "the time must say which zone it is in")
        self.assertLessEqual(before, sent)
        self.assertLessEqual(sent, datetime.now(timezone.utc) + timedelta(seconds=2))

    def test_page_cannot_set_the_sent_time_itself(self):
        body = {"roundId": "round-1", "savedAt": "2020-01-01T00:00:00+00:00",
                "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        with running(self.serve, self.directory) as url:
            self.assertEqual(submit(url, body), 400)
        self.assertFalse(self.choices.exists())

    def test_saved_memo_stays_readable_korean(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": "간격을 넓혀 주세요"}}}
        with running(self.serve, self.directory) as url:
            submit(url, body)
        self.assertIn("간격을 넓혀 주세요", self.choices.read_text(encoding="utf-8"))

    def test_restarted_server_keeps_its_origin_so_browser_drafts_survive(self):
        with running(self.serve, self.directory) as first:
            first_origin = first.netloc
        with running(self.serve, self.directory) as second:
            self.assertEqual(second.netloc, first_origin)

    def test_second_server_for_the_same_round_gets_its_own_port(self):
        with running(self.serve, self.directory) as first:
            with running(self.serve, self.directory) as second:
                self.assertNotEqual(second.port, first.port)
                self.assertEqual(request(second, "GET", second.path), 200)
                self.assertEqual(request(first, "GET", first.path), 200)

    def test_requested_port_zero_still_picks_any_free_port(self):
        with running(self.serve, self.directory) as stable:
            pass
        with running(self.serve, self.directory, port=0) as free:
            self.assertEqual(request(free, "GET", free.path), 200)
            self.assertNotEqual(free.port, 0)
        self.assertNotEqual(stable.port, 0)

    def serving(self, **options):
        server, url = self.serve.create_server(self.directory, **options)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def stop():
            if thread.is_alive():
                server.shutdown()
            server.server_close()
            thread.join()

        self.addCleanup(stop)
        return urlsplit(url), thread

    def test_server_keeps_running_after_a_submission_unless_asked_to_stop(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        url, thread = self.serving()
        self.assertEqual(submit(url, body), 200)
        thread.join(timeout=1)
        self.assertTrue(thread.is_alive())

    def test_exit_on_submit_stops_serving_once_the_choices_are_saved(self):
        body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
        url, thread = self.serving(exit_on_submit=True)
        self.assertEqual(submit(url, body), 200)
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive(), "a host waiting on the server must learn that the answer arrived")
        self.assertTrue(self.choices.exists())

    def test_refused_submission_does_not_stop_the_server(self):
        url, thread = self.serving(exit_on_submit=True)
        self.assertEqual(submit(url, {"roundId": "round-0", "choices": {"CH-01": {"pick": "after", "memo": ""}}}), 400)
        thread.join(timeout=1)
        self.assertTrue(thread.is_alive())

    def test_command_exits_cleanly_and_names_the_saved_file_after_a_submission(self):
        process = subprocess.Popen(
            [sys.executable, "-B", "-u", str(TOOLS / "serve.py"), str(self.directory), "--port", "0",
             "--exit-on-submit"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        )
        try:
            url = urlsplit(process.stdout.readline().strip())
            body = {"roundId": "round-1", "choices": {"CH-01": {"pick": "after", "memo": ""}}}
            self.assertEqual(submit(url, body), 200)
            output, errors = process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
        self.assertEqual(process.returncode, 0, errors)
        self.assertEqual(Path(output.strip()), self.choices.resolve())


if __name__ == "__main__":
    unittest.main()
