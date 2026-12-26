"""Run with: python -m unittest"""
import asyncio
import contextlib
import io
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from gatelet import App, load_env, render
from gatelet import cli, secrets
from gatelet.db import connect, to_percent_style, url_from_env
from gatelet.logs import DailyFileHandler
from gatelet.server import handle_client
from gatelet.websocket import accept_key

app = App()


@app.get("/hello/{name}")
def hello(name: str, times: int = 1, loud: bool = False):
    return {"name": name, "times": times, "loud": loud}


@app.get("/async")
async def async_route():
    return {"ok": True}


@app.get("/slow")
def slow():
    time.sleep(0.3)
    return {"ok": True}


@app.get("/crash")
def crash():
    raise RuntimeError("private detail")


@app.websocket("/ws/{name}")
async def echo(ws, name: str):
    async for message in ws:
        await ws.send(f"{name}: {message}")


def call(path, query="", method="GET"):
    status, _, body = asyncio.run(app.respond(method, path, query))
    return status, json.loads(body)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        logging.getLogger("gatelet").setLevel(logging.CRITICAL)

    def test_typed_values(self):
        self.assertEqual(
            call("/hello/Ana", "times=2&loud=true"),
            (200, {"name": "Ana", "times": 2, "loud": True}),
        )

    def test_bad_value(self):
        self.assertEqual(
            call("/hello/Ana", "times=abc"), (422, {"errors": {"times": "must be int"}})
        )

    def test_async_route(self):
        self.assertEqual(call("/async")[0], 200)

    def test_not_found_and_wrong_method(self):
        self.assertEqual(call("/nope")[0], 404)
        self.assertEqual(call("/hello/Ana", method="POST")[0], 405)

    def test_crash_hides_details(self):
        status, body = call("/crash")
        self.assertEqual(status, 500)
        self.assertNotIn("private", str(body))

    def test_blocking_functions_run_together(self):
        async def five():
            await asyncio.gather(*(app.respond("GET", "/slow", "") for _ in range(5)))

        start = time.perf_counter()
        asyncio.run(five())
        self.assertLess(time.perf_counter() - start, 1.2)  # one by one: 1.5s

    def test_unsupported_type_is_refused(self):
        with self.assertRaises(TypeError):
            @App().get("/x")
            def bad(value: list):
                pass


class ServerTests(unittest.TestCase):
    """Talks to the built-in server over a real socket."""

    def setUp(self):
        logging.getLogger("gatelet").setLevel(logging.CRITICAL)
        ready = threading.Event()

        async def main():
            self.loop, self.stop = asyncio.get_running_loop(), asyncio.Event()
            server = await asyncio.start_server(
                lambda r, w: handle_client(app, r, w), "127.0.0.1", 0
            )
            self.port = server.sockets[0].getsockname()[1]
            ready.set()
            await self.stop.wait()
            server.close()

        self.thread = threading.Thread(target=asyncio.run, args=(main(),))
        self.thread.start()
        ready.wait(5)

    def tearDown(self):
        self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join(5)

    def open(self, request):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self.addCleanup(sock.close)
        sock.sendall(request.encode())
        return sock, sock.makefile("rb")

    def upgrade(self, origin=""):
        return self.open(
            "GET /ws/Ana HTTP/1.1\r\nHost: here\r\nUpgrade: websocket\r\n"
            "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
            f"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n{origin}\r\n"
        )

    def test_http(self):
        _, reader = self.open("GET /hello/Ana HTTP/1.1\r\nHost: here\r\n\r\n")
        self.assertIn(b"200 OK", reader.readline())

    def test_bad_request(self):
        _, reader = self.open("rubbish\r\n\r\n")
        self.assertIn(b"400", reader.readline())

    def test_websocket_echo(self):
        sock, reader = self.upgrade()
        self.assertIn(b"101", reader.readline())
        while reader.readline() != b"\r\n":
            pass
        mask = b"abcd"
        data = bytes(c ^ mask[i % 4] for i, c in enumerate(b"hi"))
        sock.sendall(bytes([0x81, 0x80 | 2]) + mask + data)
        self.assertEqual(reader.read(9), bytes([0x81, 7]) + b"Ana: hi")

    def test_websocket_blocks_other_sites(self):
        _, reader = self.upgrade("Origin: http://evil.example\r\n")
        self.assertIn(b"403", reader.readline())

    def test_accept_key_from_the_standard(self):
        self.assertEqual(
            accept_key("dGhlIHNhbXBsZSBub25jZQ=="), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
        )


class FileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_views_escape_values(self):
        page = self.folder / "page.html"
        page.write_text("<p>$name</p>", encoding="utf-8")
        self.assertEqual(render(page, name="<b>"), "<p>&lt;b&gt;</p>")

    def test_env_file(self):
        file = self.folder / ".env"
        file.write_text('A="x # y"\nB=1 # note\nC=file\n', encoding="utf-8")
        with mock.patch.dict(os.environ, {"C": "system"}, clear=True):
            load_env(file)
            self.assertEqual(dict(os.environ), {"A": "x # y", "B": "1", "C": "system"})

    def test_one_log_file_per_day(self):
        handler = DailyFileHandler(self.folder)
        for days_ago in (1, 0):
            record = logging.makeLogRecord({"msg": "hello"})
            record.created = time.time() - days_ago * 86400
            handler.emit(record)
        handler.close()
        self.assertEqual(len(list(self.folder.glob("*.log"))), 2)


class CommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.project = Path(folder.name) / "shop"

    def new(self):
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["new", str(self.project)])

    def test_new_project_answers_requests(self):
        self.new()
        code = (
            "import asyncio, main\n"
            "for path in ('/', '/hello/Asha'):\n"
            "    print(asyncio.run(main.app.respond('GET', path, ''))[0])"
        )
        root = str(Path(__file__).parent.parent)
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=self.project, capture_output=True,
            text=True, env={**os.environ, "PYTHONPATH": root},
        )
        self.assertEqual(result.stdout.split(), ["200", "200"], result.stderr)

    def test_new_never_replaces_files(self):
        self.project.mkdir()
        (self.project / "main.py").write_text("mine")
        with self.assertRaises(SystemExit):
            self.new()
        self.assertEqual((self.project / "main.py").read_text(), "mine")
        self.assertEqual(len(list(self.project.iterdir())), 1)

    def test_run_without_a_project(self):
        self.project.mkdir()
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.project)
        with self.assertRaisesRegex(SystemExit, "gatelet new"):
            cli.main(["run"])
        os.chdir(old)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db = connect("sqlite:///:memory:")
        self.db.execute("CREATE TABLE items (name TEXT)")

    def tearDown(self):
        self.db.slots.get().close()

    def test_values_are_not_sql(self):
        text = "a'; DROP TABLE items;--"
        self.db.execute("INSERT INTO items VALUES (?)", [text])
        self.assertEqual(self.db.one("SELECT name FROM items"), {"name": text})

    def test_failed_transaction_saves_nothing(self):
        with self.assertRaises(RuntimeError):
            with self.db.transaction() as tx:
                tx.execute("INSERT INTO items VALUES (?)", ["x"])
                raise RuntimeError
        self.assertEqual(self.db.all("SELECT * FROM items"), [])

    def test_question_marks_inside_quotes_stay(self):
        self.assertEqual(to_percent_style("SELECT '?' , ?", "mysql"), "SELECT '?' , %s")

    def test_url_from_settings(self):
        settings = {"DB_TYPE": "mysql", "DB_USER": "u", "DB_PASSWORD": "p@s/s", "DB_NAME": "shop"}
        with mock.patch.dict(os.environ, settings, clear=True):
            self.assertEqual(url_from_env(), "mysql://u:p%40s%2Fs@localhost/shop")


class SecretTests(unittest.TestCase):
    def test_system_variables_win(self):
        fake = {"aws": lambda name: {"KEEP": "cloud", "NEW": name}}
        settings = {"SECRETS_SOURCE": "aws", "AWS_SECRET_NAME": "prod", "KEEP": "system"}
        with mock.patch.dict(os.environ, settings, clear=True):
            with mock.patch.dict(secrets.SOURCES, fake):
                secrets.load_secrets(keep={"KEEP"})
            self.assertEqual((os.environ["KEEP"], os.environ["NEW"]), ("system", "prod"))

    def test_unknown_source(self):
        with mock.patch.dict(os.environ, {"SECRETS_SOURCE": "other"}, clear=True):
            with self.assertRaises(ValueError):
                secrets.load_secrets()


if __name__ == "__main__":
    unittest.main()
