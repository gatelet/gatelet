"""The App class: register routes and answer requests."""
import asyncio
import inspect
import json
import os
import re
import time
from http import HTTPStatus
from urllib.parse import parse_qsl, urlsplit

from .logs import logger
from .openapi import docs_page, openapi
from .params import CONVERTERS, read_params
from .server import serve
from .views import Html
from .websocket import WebSocket


def to_pattern(path):
    """Turn "/hello/{name}" into a regular expression."""
    parts = re.split(r"\{(\w+)\}", path)  # text, name, text, name, ...
    regex = ""
    for index, part in enumerate(parts):
        regex += f"(?P<{part}>[^/]+)" if index % 2 else re.escape(part)
    return re.compile(regex)


class App:
    def __init__(self, title="Gatelet app", version="1.0.0", docs=True):
        """docs=False turns off /docs and /openapi.json."""
        self.title, self.version, self.docs = title, version, docs
        self.routes = []  # (method, path, function, parameters)
        self.patterns = {}  # path: regular expression

    def get(self, path):
        return self.route(path, "GET")

    def post(self, path):
        return self.route(path, "POST")

    def websocket(self, path):
        return self.route(path, "WEBSOCKET")

    def route(self, path, method):
        """Decorator that connects a URL to your function."""
        def decorator(func):
            params = inspect.signature(func).parameters
            if method == "WEBSOCKET":
                if not inspect.iscoroutinefunction(func) or not params:
                    raise TypeError(f"{func.__name__}: use 'async def' with 'ws' first")
                params = dict(list(params.items())[1:])  # skip ws
            for p in params.values():
                if p.annotation is not p.empty and p.annotation not in CONVERTERS:
                    raise TypeError(f"{func.__name__}: '{p.name}' must be str, int, float or bool")
            self.routes.append((method, path, func, params))
            self.patterns[path] = to_pattern(path)
            return func

        return decorator

    async def handle(self, method, path, query):
        """Return (status, data) for one request."""
        status, message = 404, "Not found"

        for route_method, route_path, func, params in self.routes:
            match = self.patterns[route_path].fullmatch(path)
            if not match or route_method == "WEBSOCKET":
                continue
            if route_method != method:
                status, message = 405, "Method not allowed"
                continue

            raw = {**dict(parse_qsl(query, keep_blank_values=True)), **match.groupdict()}
            args, errors = read_params(params, raw)
            if errors:
                return 422, {"errors": errors}
            if inspect.iscoroutinefunction(func):
                return 200, await func(**args)
            return 200, await asyncio.to_thread(func, **args)  # runs in a thread

        if self.docs and method == "GET" and status == 404:  # your own routes win
            if path == "/docs":
                return 200, docs_page(self)
            if path == "/openapi.json":
                return 200, openapi(self)
        return status, {"error": message}

    def match_websocket(self, path, query, headers):
        """Return (status, function, arguments) for a WebSocket request."""
        # Stop other websites from opening sockets in a visitor's browser.
        origin = headers.get("origin")
        if origin and urlsplit(origin).netloc != headers.get("host"):
            return 403, None, None

        for method, route_path, func, params in self.routes:
            match = self.patterns[route_path].fullmatch(path)
            if match and method == "WEBSOCKET":
                raw = {**dict(parse_qsl(query, keep_blank_values=True)), **match.groupdict()}
                args, errors = read_params(params, raw)
                return (422, None, None) if errors else (101, func, args)

        return 404, None, None

    async def run_websocket(self, func, ws, args):
        try:
            await func(ws, **args)
            await ws.close()
        except ConnectionError:
            pass  # the client went away
        except Exception:
            logger.exception("Error in WebSocket %s", func.__name__)
            await ws.close(1011)

    async def asgi_websocket(self, scope, receive, send):
        await receive()  # websocket.connect
        headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
        status, func, args = self.match_websocket(
            scope["path"], scope["query_string"].decode("latin-1"), headers
        )
        logger.info("WEBSOCKET %r %s", scope["path"], status)
        if status != 101:
            await send({"type": "websocket.close", "code": 1008})
            return
        await send({"type": "websocket.accept"})
        closed = False

        async def ws_receive():
            nonlocal closed
            event = await receive()
            if event["type"] == "websocket.disconnect":
                closed = True
                return None
            text = event.get("text")
            return event.get("bytes") if text is None else text

        async def ws_send(message):
            if closed:
                raise ConnectionError("WebSocket is closed")
            key = "text" if isinstance(message, str) else "bytes"
            await send({"type": "websocket.send", key: message})

        async def ws_close(code=1000):
            nonlocal closed
            if not closed:
                closed = True
                await send({"type": "websocket.close", "code": code})

        await self.run_websocket(func, WebSocket(ws_receive, ws_send, ws_close), args)

    async def respond(self, method, path, query):
        """Return (status, content type, bytes) and log the request."""
        start = time.perf_counter()
        status, content_type, body = await self.build_response(method, path, query)
        # The query string is not logged: it can hold passwords or tokens.
        ms = (time.perf_counter() - start) * 1000
        logger.info("%s %r %s %.1fms", method, path, status, ms)
        return status, content_type, body

    async def build_response(self, method, path, query):
        """A crash becomes a 500."""
        try:
            status, data = await self.handle(method, path, query)
            if isinstance(data, Html):
                return status, "text/html; charset=utf-8", data.encode()
            return status, "application/json", json.dumps(data, default=str).encode()
        except Exception:
            logger.exception("Error while handling %s %r", method, path)
            return 500, "application/json", b'{"error": "Internal server error"}'

    async def __call__(self, scope, receive, send):
        """The standard async interface (ASGI), for production servers."""
        if scope["type"] == "websocket":
            return await self.asgi_websocket(scope, receive, send)
        if scope["type"] != "http":
            raise NotImplementedError("unsupported request type")

        status, content_type, body = await self.respond(
            scope["method"], scope["path"], scope["query_string"].decode("latin-1")
        )
        headers = [
            (b"content-type", content_type.encode()),
            (b"content-length", str(len(body)).encode()),
        ]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def run(self, host=None, port=None, threads=None):
        """Settings not given here come from HOST, PORT and THREADS."""
        serve(
            self,
            host or os.getenv("HOST", "127.0.0.1"),
            int(port or os.getenv("PORT", 8000)),
            int(threads or os.getenv("THREADS", 20)),
        )
