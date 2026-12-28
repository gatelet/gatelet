"""Run with: python -m unittest"""
import asyncio
import contextlib
import io
import json
import logging
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from gatelet import App, check_password, hash_password, load_env, make_token, render
from gatelet import ai, auth, cli, secrets
from gatelet.db import connect, to_percent_style, url_from_env
from gatelet.env import add_setting, read_text
from gatelet.logs import DailyFileHandler
from gatelet.params import CONVERTERS
from gatelet.security import allowed_hosts
from gatelet.scaffold import connect_routes, plural_of
from gatelet.server import free_port, handle_client
from gatelet.starter import FILES
from gatelet.tips import find_tips
from gatelet.websocket import accept_key

KNOWN_JWT = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiJhc2hhIiwiZXhwIjo5OTk5OTk5OTk5fQ."
    "q3mtsc9vH1za3ITTnMGpQg13srLA-CdOMorHFHfLF3U"
)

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


class DocsTests(unittest.TestCase):
    def setUp(self):
        logging.getLogger("gatelet").setLevel(logging.CRITICAL)
        self.app = App(title="Shop <1>")

        @self.app.get("/items/{id}")
        def get_item(id: int, sort: str = "name"):
            """Return one item."""

    def fetch(self, path, app=None):
        return asyncio.run((app or self.app).respond("GET", path, ""))

    def spec(self):
        return json.loads(self.fetch("/openapi.json")[2])

    def test_route_is_described(self):
        item = self.spec()["paths"]["/items/{id}"]["get"]
        self.assertEqual((item["summary"], item["description"]), ("Get item", "Return one item."))
        self.assertEqual(item["parameters"], [
            {"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}},
            {"name": "sort", "in": "query", "required": False,
             "schema": {"type": "string", "default": "name"}},
        ])

    def test_new_route_appears(self):
        self.assertNotIn("/new", self.spec()["paths"])
        self.app.post("/new")(lambda: None)
        self.assertIn("post", self.spec()["paths"]["/new"])

    def test_page_escapes_the_title(self):
        status, headers, body = self.fetch("/docs")
        self.assertEqual((status, headers["Content-Type"]), (200, "text/html; charset=utf-8"))
        self.assertIn(b"Shop &lt;1&gt;", body)

    def test_docs_can_be_off_or_replaced(self):
        self.assertEqual(self.fetch("/docs", App(docs=False))[0], 404)
        self.app.get("/docs")(lambda: "mine")
        self.assertEqual(self.fetch("/docs")[2], b'"mine"')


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

    def test_line_break_in_method_is_refused(self):
        _, reader = self.open("GET\nFAKE / HTTP/1.1\r\nHost: here\r\n\r\n")
        self.assertIn(b"400", reader.readline())

    def read_reply(self, reader):
        """Return (status line, headers, body)."""
        first, headers = reader.readline(), {}
        while (line := reader.readline()) != b"\r\n":
            name, _, value = line.decode().partition(": ")
            headers[name] = value.strip()
        return first, headers, reader.read(int(headers["Content-Length"]))

    def test_one_connection_carries_many_requests(self):
        ask = "GET /hello/{} HTTP/1.1\r\nHost: here\r\n{}\r\n"
        sock, reader = self.open(ask.format("Ana", "") + ask.format("Ben", ""))
        for name in (b"Ana", b"Ben"):
            _, headers, body = self.read_reply(reader)
            self.assertEqual(headers["Connection"], "keep-alive")
            self.assertIn(name, body)
        sock.sendall(ask.format("Eva", "Connection: close\r\n").encode())
        self.assertIn(b"Eva", self.read_reply(reader)[2])
        self.assertEqual(reader.read(), b"")  # closed

    def test_old_clients_get_a_closed_connection(self):
        _, reader = self.open("GET /hello/Ana HTTP/1.0\r\n\r\n")
        self.assertEqual(self.read_reply(reader)[1]["Connection"], "close")
        self.assertEqual(reader.read(), b"")

    def test_unclear_length_cannot_hide_a_second_request(self):
        for lines in ("Transfer-Encoding: chunked\r\n", "Content-Length: +1\r\n",
                      "Content-Length: 1\r\nContent-Length: 2\r\n", "Content-Length : 1\r\n",
                      "X: 1\nContent-Length: 1\r\n", " Content-Length: 1\r\n"):
            with self.subTest(lines):
                _, reader = self.open(
                    f"POST /x HTTP/1.1\r\nHost: here\r\n{lines}\r\n"
                    "GET /async HTTP/1.1\r\n\r\n"
                )
                reply = reader.read()
                self.assertIn(b"400 Bad Request", reply)
                self.assertEqual(reply.count(b"HTTP/1.1"), 1)

    def test_head_has_no_body(self):
        _, reader = self.open(
            "HEAD /async HTTP/1.1\r\nHost: here\r\nConnection: close\r\n\r\n"
        )
        self.assertTrue(reader.read().endswith(b"\r\n\r\n"))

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
        page.write_text("<h1>$name</h1>", encoding="utf-8")  # a changed page is read again
        self.assertEqual(render(page, name="x"), "<h1>x</h1>")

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

    def test_add_creates_a_working_page_and_api(self):
        self.new()
        root = str(Path(__file__).parent.parent)

        def python(*args):
            return subprocess.run(
                [sys.executable, *args], cwd=self.project, capture_output=True, text=True,
                env={**os.environ, "PYTHONPATH": root},
            )

        for name in ("product", "Order"):  # ORDER is a word in SQL
            result = python("-m", "gatelet", "add", name)
            self.assertEqual(result.returncode, 0, result.stderr)
        code = (
            "import asyncio, main\n"
            "form = {'content-type': 'application/x-www-form-urlencoded'}\n"
            "def call(method, path, body=b''):\n"
            "    print(asyncio.run(main.app.respond(method, path, '', form, body))[2].decode())\n"
            "call('POST', '/api/products', b'name=Red+pen')\n"
            "call('GET', '/api/products')\n"
            "call('GET', '/products')\n"
            "print(asyncio.run(main.app.respond('GET', '/api/products', 'page_number=2'))[2])\n"
            "print(asyncio.run(main.app.respond('GET', '/api/products', 'page_number=-9'))[0])\n"
            "call('GET', '/api/orders')\n"
            "call('GET', '/hello/Asha')"
        )
        result = python("-c", code)
        for text in ('{"products": [{"id": 1, "name": "Red pen"}]}', "<p>Red pen</p>",
                     '{"orders": []}', "Hello Asha", """b'{"products": []}'\n200"""):
            self.assertIn(text, result.stdout, result.stderr)
        self.assertIn("No speed tips", python("-m", "gatelet", "check").stdout)

        before = (self.project / "app" / "routes.py").read_text()
        self.assertIn("already exist", python("-m", "gatelet", "add", "product").stderr)
        self.assertIn("Use letters", python("-m", "gatelet", "add", "../x").stderr)
        self.assertEqual((self.project / "app" / "routes.py").read_text(), before)

    def test_routes_with_another_shape_are_left_alone(self):
        for text in ("def register(app): pass\n", "x = 1\n", "def register(\n",
                     "def register(web):\n    pass\n"):
            self.assertIsNone(connect_routes(text, "import x", "app.get()"), text)
        self.assertEqual(
            connect_routes("def register(app):\n  pass\n\n\ny = 1", "import x", "a\nb"),
            "import x\ndef register(app):\n  pass\n  a\n  b\n\n\ny = 1\n",
        )

    def test_env_example_has_every_setting(self):
        root = Path(__file__).parent.parent
        example = FILES[".env.example"]
        self.assertEqual((root / ".env.example").read_text(encoding="utf-8"), example)
        used = set()
        for file in (root / "gatelet").glob("*.py"):
            used |= set(re.findall(r'getenv\("([A-Z_]+)"', file.read_text(encoding="utf-8")))
        used |= {"AWS_SECRET_NAME", "AZURE_VAULT_URL"}
        for provider, (key, *_) in ai.PROVIDERS.items():
            used |= {key, f"{provider.upper()}_MODEL"}
        used -= {"GATELET_TIPS", "SECRETS"}  # internal, and an older style
        self.assertEqual(set(re.findall(r"^(?:# )?([A-Z_]+)=", example, re.MULTILINE)), used)

    def test_env_command_adds_the_example_once(self):
        self.new()
        file = self.project / ".env.example"
        self.assertRegex(file.read_text(), r"(?m)^SECRET_KEY=$")  # no real key
        file.unlink()
        folder = os.getcwd()
        self.addCleanup(os.chdir, folder)
        os.chdir(self.project)
        with contextlib.redirect_stdout(io.StringIO()):
            cli.main(["env"])
        self.assertEqual(file.read_text(encoding="utf-8"), FILES[".env.example"])
        with self.assertRaises(SystemExit):
            cli.main(["env"])
        os.chdir(folder)

    def test_plural(self):
        for name, plural in (("product", "products"), ("category", "categories"),
                             ("box", "boxes"), ("day", "days"), ("news", "news")):
            self.assertEqual(plural_of(name), plural)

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


class SecurityTests(unittest.TestCase):
    def setUp(self):
        logging.getLogger("gatelet").setLevel(logging.CRITICAL)
        self.app = App()
        self.app.hosts = allowed_hosts("127.0.0.1")
        self.app.get("/data")(lambda: 1)
        self.app.post("/data")(lambda: 1)

    def status(self, method, **headers):
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        return asyncio.run(self.app.respond(method, "/data", "", headers))[0]

    def test_unknown_host_is_refused(self):
        self.assertEqual(self.status("GET", host="evil.com:8000"), 403)
        self.assertEqual(self.status("GET", host="[bad"), 403)
        for host in ("127.0.0.1:8000", "localhost", "[::1]:8000", "shop.localhost:8000"):
            self.assertEqual(self.status("GET", host=host), 200, host)

    def test_allowed_hosts_setting(self):
        with mock.patch.dict(os.environ, {"ALLOWED_HOSTS": "shop.example.com"}):
            self.app.hosts = allowed_hosts("0.0.0.0")
        self.assertEqual(self.status("GET", host="shop.example.com"), 200)
        self.assertEqual(self.status("GET", host="evil.com"), 403)

    def test_post_from_another_website_is_refused(self):
        host = "127.0.0.1:8000"
        own, other = f"http://{host}", "http://evil.com"
        self.assertEqual(self.status("POST", host=host, origin=other), 403)
        self.assertEqual(self.status("POST", host=host, sec_fetch_site="cross-site"), 403)
        self.assertEqual(self.status("POST", host=host, origin="http://["), 403)
        self.assertEqual(self.status("POST", host=host, origin=own), 200)
        self.assertEqual(self.status("POST", host=host), 200)  # curl and other servers

    def test_nan_and_infinity_are_refused(self):
        for text in ("nan", "inf", "-inf", "1e999"):
            with self.assertRaises(ValueError):
                CONVERTERS[float](text)


class PageTests(unittest.TestCase):
    def page(self, text, **values):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "page.html")
            file.write_text(text, encoding="utf-8")
            return render(file, **values)

    def test_links_cannot_run_code(self):
        for bad in ("javascript:x", " JavaScript:x", "java\tscript:x", "data:text/html,x"):
            self.assertEqual(self.page('<a href="$x">', x=bad), '<a href="#">', bad)
        for good in ("/p?a=b:c", "https://a.b", "mailto:a@b.c", "#top"):
            self.assertEqual(self.page('<a href="$x">', x=good), f'<a href="{good}">')

    def test_values_in_unsafe_places_are_refused(self):
        for text in (
            "<script>let a = '$x'</script>", "<style>$x</style>", "<!-- $x -->",
            '<a onclick="go($x)">', "<p title=$x>", '<p $x="1">', "<$x>", '<p title="$x>',
            '<script src="$x"></script>', '<base href="$x">', '<p style="$x">',
        ):
            with self.assertRaises(ValueError, msg=text):
                self.page(text, x="1")

    def test_only_scripts_from_the_page_can_run(self):
        page = self.page('<script>f("$$")</script>')
        self.assertEqual(page, f'<script nonce="{page.nonce}">f("$")</script>')
        app = App()
        app.get("/")(lambda: page)
        headers = asyncio.run(app.respond("GET", "/", ""))[1]
        self.assertIn(f"'nonce-{page.nonce}'", headers["Content-Security-Policy"])


@mock.patch.dict(os.environ, {"SECRET_KEY": "k" * 32})
class LoginTests(unittest.TestCase):
    def test_password(self):
        saved = hash_password("pass word")
        self.assertNotEqual(saved, hash_password("pass word"))  # a new salt each time
        self.assertTrue(check_password("pass word", saved))
        self.assertFalse(check_password("other", saved))
        self.assertFalse(check_password("other", None))

    def test_token(self):
        token = make_token("asha")
        self.assertEqual(auth.read_token(token), "asha")
        self.assertIsNone(auth.read_token(make_token("asha", minutes=-1)))
        head, claims, signature = token.split(".")
        other = auth.to_text(b'{"sub":"admin","exp":99999999999}')
        none = auth.to_text(b'{"alg":"none","typ":"JWT"}')
        for bad in (f"{head}.{other}.{signature}", f"{none}.{other}.", token + "x", "", "a.b.c"):
            self.assertIsNone(auth.read_token(bad), bad)
        with mock.patch.dict(os.environ, {"SECRET_KEY": "z" * 32}):
            self.assertIsNone(auth.read_token(token))

    def test_known_jwt(self):  # signature made with another JWT library
        with mock.patch.dict(os.environ, {"SECRET_KEY": "0123456789abcdef0123456789abcdef"}):
            self.assertEqual(auth.read_token(KNOWN_JWT), "asha")

    def test_protected_route(self):
        app = App()
        app.get("/me", login=True)(lambda user: user)

        def call(headers, query=""):
            logging.getLogger("gatelet").setLevel(logging.CRITICAL)
            status, _, body = asyncio.run(app.respond("GET", "/me", query, headers))
            return status, json.loads(body)

        self.assertEqual(call({}, "user=admin"), (401, {"error": "Log in first"}))
        self.assertEqual(call({"authorization": "Bearer x.y.z"})[0], 401)
        good = {"authorization": "Bearer " + make_token("asha")}
        self.assertEqual(call(good, "user=admin"), (200, "asha"))

    def test_secret_key_is_needed(self):
        with mock.patch.dict(os.environ, {"SECRET_KEY": "short"}):
            with self.assertRaises(RuntimeError):
                App().get("/me", login=True)(lambda: 1)

    def test_run_adds_a_missing_secret_key(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".env").write_text("PORT=8000")
            code = "from gatelet import App; App().get('/me', login=True)(lambda: 1)"
            root = str(Path(__file__).parent.parent)
            env = {**os.environ, "PYTHONPATH": root}
            del env["SECRET_KEY"]

            def start(**more):
                return subprocess.run([sys.executable, "-c", code], cwd=folder, text=True,
                                      capture_output=True, env={**env, **more})

            self.assertIn("Login needs SECRET_KEY", start().stderr)  # not on a server
            self.assertIn("was added", start(GATELET_TIPS="1").stdout)
            text = Path(folder, ".env").read_text()
            self.assertRegex(text, r"^PORT=8000\nSECRET_KEY=[0-9a-f]{64}\n$")
            result = start(GATELET_TIPS="1")
            self.assertEqual((result.returncode, result.stdout), (0, ""), result.stderr)
            self.assertEqual(Path(folder, ".env").read_text(), text)

    def test_add_setting(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, ".env")
            for old, new in (
                (None, "KEY=v\n"), ("A=1\r\n", "A=1\r\nKEY=v\n"),
                ("KEY= # empty\nB=2\n", "KEY=v\nB=2\n"), ("#KEY=1\n", "#KEY=1\nKEY=v\n"),
            ):
                if old is not None:
                    file.write_bytes(old.encode("utf-16"))  # as Windows PowerShell saves it
                self.assertTrue(add_setting("KEY", "v", file))
                self.assertEqual(read_text(file), new)
            self.assertFalse(add_setting("KEY", "other", file))
            self.assertEqual(read_text(file), new)


class BodyTests(unittest.TestCase):
    def post(self, body, kind="application/json"):
        logging.getLogger("gatelet").setLevel(logging.CRITICAL)
        app = App()

        @app.post("/items")
        def add(name: str, price: float, count: int = 1, new: bool = False):
            return [name, price, count, new]

        reply = app.respond("POST", "/items", "", {"content-type": kind}, body)
        status, _, data = asyncio.run(reply)
        return status, json.loads(data)

    def test_json_and_form(self):
        body = b'{"name": "Pen", "price": 9, "new": true}'
        self.assertEqual(self.post(body), (200, ["Pen", 9.0, 1, True]))
        form = "application/x-www-form-urlencoded; charset=utf-8"
        self.assertEqual(self.post(b"name=Red+pen&price=9.5", form), (200, ["Red pen", 9.5, 1, False]))

    def test_wrong_types(self):
        body = b'{"name": 5, "price": NaN, "count": true, "new": 1}'
        status, reply = self.post(body)
        self.assertEqual((status, sorted(reply["errors"])), (422, ["count", "name", "new", "price"]))

    def test_broken_body(self):
        for body in (b"{", b"[1]", b"\xff", b"[" * 200_000):
            self.assertEqual(self.post(body)[0], 400)


class PortTests(unittest.TestCase):
    def test_next_port_when_one_is_in_use(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            used = other.getsockname()[1]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                port = free_port("127.0.0.1", used)
            self.assertGreater(port, used)
            self.assertIn(f"Port {used} is not available, using {port} instead", output.getvalue())


class ReloadTests(unittest.TestCase):
    def test_new_api_shows_up_without_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            main = Path(folder, "main.py")
            code = "from gatelet import App\napp = App()\n"
            main.write_text(code)
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            process = subprocess.Popen(
                [sys.executable, "-m", "gatelet", "run", "--port", str(port)], cwd=folder,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent)},
            )
            try:
                self.assertTrue(self.wait_for(port, "openapi"))
                main.write_text(code + "app.get('/added')(lambda: 1)\n")
                self.assertTrue(self.wait_for(port, "/added"))
            finally:
                main.write_text("raise SystemExit")  # ends the app itself on every system
                self.wait_until_closed(port)
                process.terminate()
                # The output ends only when the restarted app has exited too.
                # Until then, Windows cannot delete the folder it runs in.
                process.communicate(timeout=20)
                time.sleep(0.2)

    def read(self, port):
        url = f"http://127.0.0.1:{port}/openapi.json"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(url, timeout=2) as reply:
                return reply.read().decode()
        except OSError:
            return ""

    def wait_for(self, port, text):
        return any(text in self.read(port) or time.sleep(0.1) for _ in range(150))

    def wait_until_closed(self, port):
        return any(not self.read(port) or time.sleep(0.1) for _ in range(150))


class TipTests(unittest.TestCase):
    def tips(self, code):
        return " ".join(text for _, text in find_tips(code))

    def test_slow_code_gets_a_tip(self):
        for code, words in (
            ("async def f():\n  time.sleep(1)", "asyncio.sleep"),
            ("async def f():\n  return db.all(sql)", "stops all other requests"),
            ("from app.models import item as model\nasync def f(): model.find()", '"def f"'),
            ("for i in ids:\n  db.one(sql, [i])", "JOIN or IN"),
            ("x = [db.one(sql, [i]) for i in ids]", "JOIN or IN"),
            ("for i in ids:\n  db.execute(sql, [i])", "db.transaction()"),
            ("def f():\n  db = connect(url)", "top of the file"),
            ("db.all('SELECT * FROM t LIMIT 5')", "columns you need"),
            ("db.all('SELECT a FROM t ORDER BY a')", "Add LIMIT"),
        ):
            with self.subTest(code):
                self.assertIn(words, self.tips(code))

    def test_good_code_gets_none(self):
        for code in (
            "async def f():\n  await asyncio.sleep(1)",
            "async def f():\n  return await asyncio.to_thread(db.all, sql)",
            "def f():\n  time.sleep(1)",
            "for row in db.all(sql):\n  print(row)",
            "x = [row['a'] for row in db.all(sql)]",
            "with db.transaction() as tx:\n  for i in ids:\n    tx.execute(sql, [i])",
            "with db.transaction():\n  x = [all(i) for i in ids]",
            "db.all('SELECT a FROM t WHERE b = ?', [1])",
            "for i in ids: db.one(sql, [i])  # tip: ok",
            "this is not python",
        ):
            with self.subTest(code):
                self.assertEqual(self.tips(code), "")

    def test_request_with_many_queries_gets_a_tip_once(self):
        db = connect("sqlite:///:memory:")
        self.addCleanup(lambda: db.slots.get().close())
        with mock.patch.dict(os.environ, {"GATELET_TIPS": "1"}):
            busy = App()
        busy.get("/many")(lambda: [db.one("SELECT 1") for _ in range(12)] and 1)
        logging.getLogger("gatelet").setLevel(logging.INFO)
        with self.assertLogs("gatelet", "WARNING") as logs:
            for _ in range(2):
                asyncio.run(busy.respond("GET", "/many", ""))
        self.assertEqual(len(logs.output), 1)
        self.assertIn("ran 12 database queries", logs.output[0])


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

    def test_threads_can_read_while_another_saves(self):
        with tempfile.TemporaryDirectory() as folder:
            db = connect(f"sqlite:///{Path(folder, 'a.db').as_posix()}")
            db.execute("CREATE TABLE t (n INTEGER)")
            try:
                with db.transaction() as tx:
                    tx.execute("INSERT INTO t VALUES (1)")
                    with ThreadPoolExecutor(8) as pool:
                        count = "SELECT COUNT(*) AS c FROM t"
                        rows = list(pool.map(lambda _: db.one(count), range(40)))
                self.assertEqual(rows, [{"c": 0}] * 40)
                self.assertEqual(db.one("SELECT n FROM t"), {"n": 1})
                self.assertIsNone(db.one("SELECT n FROM t WHERE n = 2"))
            finally:
                while not db.slots.empty():
                    connection = db.slots.get()
                    if connection:
                        connection.close()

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
