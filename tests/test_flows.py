"""Login flow and a full sync against a local fake Moodle server (no real account needed)."""
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quadratlader as q  # noqa: E402

SITE = {"userid": 7}
COURSES = [{"id": 1, "shortname": "MA1", "fullname": "Mathe 1"}]


class Tty:
    def __init__(self, tty):
        self.tty = tty

    def isatty(self):
        return self.tty


class LoginFlow(unittest.TestCase):
    """You log in once; the stored token is reused until Moodle rejects it."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        cfg = Path(self.dir.name)
        self.token_file = cfg / "token"
        self.patches = [mock.patch.object(q, "config_dir", lambda: cfg),
                        mock.patch.object(q, "LEGACY_TOKEN", cfg / "legacy")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def run_list(self, tty, api_side_effect, login_token="fresh"):
        def fake_login(base, ctx, path):
            q.save_token(path, login_token)
            return login_token
        with mock.patch.object(q, "api", side_effect=api_side_effect) as api, \
                mock.patch.object(q, "login", side_effect=fake_login) as login, \
                mock.patch.object(sys, "stdin", Tty(tty)), redirect_stdout(io.StringIO()):
            q.run(q.argparse.Namespace(command="sync", base_url=None, out=None,
                                       courses=None, list=True))
        return api, login

    def ok_api(self, base, ctx, token, fn, **kw):
        return SITE if fn == "core_webservice_get_site_info" else COURSES

    def test_stored_token_is_reused_without_login(self):
        q.save_token(self.token_file, "stored")
        api, login = self.run_list(True, self.ok_api)
        login.assert_not_called()
        self.assertTrue(all(c.args[2] == "stored" for c in api.call_args_list))

    def test_first_run_logs_in_once_then_reuses_token(self):
        _, login = self.run_list(True, self.ok_api)
        self.assertEqual(login.call_count, 1)
        _, login = self.run_list(True, self.ok_api)
        login.assert_not_called()

    def test_invalid_token_asks_for_login_again(self):
        q.save_token(self.token_file, "expired")

        def api(base, ctx, token, fn, **kw):
            if token == "expired":
                raise q.TokenInvalid("invalid")
            return self.ok_api(base, ctx, token, fn)
        api_mock, login = self.run_list(True, api)
        self.assertEqual(login.call_count, 1)
        self.assertEqual(api_mock.call_args_list[-1].args[2], "fresh")
        self.assertEqual(q.read_token(self.token_file), "fresh")

    def test_network_error_does_not_ask_for_login(self):
        q.save_token(self.token_file, "stored")
        with self.assertRaises(RuntimeError):
            self.run_list(True, RuntimeError("connection to Moodle dropped repeatedly"))

    def test_no_password_prompt_without_terminal(self):
        with self.assertRaises(SystemExit):
            _, login = self.run_list(False, self.ok_api)
        q.save_token(self.token_file, "expired")
        with self.assertRaises(q.TokenInvalid):
            self.run_list(False, q.TokenInvalid("invalid"))


class FakeMoodle(BaseHTTPRequestHandler):
    files = {}      # path -> (bytes, timemodified)
    tokens_seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        if form["wstoken"][0] != "good":
            return self.reply({"exception": "x", "errorcode": "invalidtoken", "message": "Invalid token"})
        base = f"http://127.0.0.1:{self.server.server_port}"
        contents = [{"type": "file", "filename": Path(p).name, "filepath": "/",
                     "filesize": len(data), "timemodified": ts,
                     "fileurl": f"{base}/pluginfile.php/{urllib.parse.quote(p)}"}
                    for p, (data, ts) in self.files.items()]
        self.reply([{"name": "Week 1: Intro", "modules": [{"modname": "folder", "contents": contents}]}])

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        self.tokens_seen.append(urllib.parse.parse_qs(url.query).get("token", [""])[0])
        key = urllib.parse.unquote(url.path.split("/pluginfile.php/", 1)[1])
        data = self.files[key][0]
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def reply(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class SyncAgainstFakeMoodle(unittest.TestCase):
    def setUp(self):
        FakeMoodle.files = {"Skript.pdf": (b"v1-data", 1_700_000_000),
                            "Übung: 1?.pdf": (b"ue", 1_700_000_000),
                            "CON.txt": (b"reserved name", 1_700_000_000),
                            "Datenschutz.pdf": (b"skip me", 1_700_000_000)}
        FakeMoodle.tokens_seen = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMoodle)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def sync(self):
        with redirect_stdout(io.StringIO()):
            return q.sync(self.base, None, "good", [{"id": 1, "shortname": "MA1"}], self.out)

    def test_full_cycle(self):
        c = self.sync()
        self.assertEqual((c["new"], c["failed"]), (3, 0))
        week = self.out / "MA1" / "Week 1_ Intro"
        self.assertEqual(sorted(p.name for p in week.iterdir()),
                         sorted(["Skript.pdf", "Übung_ 1_.pdf", "_CON.txt"]))
        self.assertEqual((week / "Skript.pdf").read_bytes(), b"v1-data")
        self.assertEqual(int((week / "Skript.pdf").stat().st_mtime), 1_700_000_000)
        self.assertEqual(set(FakeMoodle.tokens_seen), {"good"})

        c = self.sync()  # nothing new
        self.assertEqual((c["new"], c["updated"], c["unchanged"]), (0, 0, 3))

        FakeMoodle.files["Skript.pdf"] = (b"version 2, longer", 1_800_000_000)
        c = self.sync()  # changed in Moodle: saved next to the old file
        self.assertEqual(c["updated"], 1)
        self.assertEqual((week / "Skript.pdf").read_bytes(), b"v1-data")
        newer = q.updated_name(week / "Skript.pdf", 1_800_000_000)
        self.assertEqual(newer.read_bytes(), b"version 2, longer")

        c = self.sync()  # and only once
        self.assertEqual((c["new"], c["updated"]), (0, 0))
        self.assertEqual(list(self.out.rglob("*.part")), [])

    def test_invalid_token_is_reported(self):
        with self.assertRaises(q.TokenInvalid):
            q.api(self.base, None, "bad", "core_webservice_get_site_info")


if __name__ == "__main__":
    unittest.main()
