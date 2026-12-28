"""The App class: register routes and answer requests."""
import asyncio
import inspect
import json
import os
import re
import time
from http import HTTPStatus
from urllib.parse import parse_qsl

from .auth import secret_key, user_from
from .body import MAX_BODY, BadBody, read_body
from .db import query_count
from .logs import logger
from .openapi import docs_page, openapi
from .params import CONVERTERS, read_params
from .security import allowed_hosts, is_known_host, is_own_page
from .server import serve
from .views import Html
from .websocket import WebSocket

MANY_QUERIES = 10
SLOW_MS = 500


def to_pattern(path):
    """Turn "/hello/{name}" into a regular expression."""
    parts = re.split(r"\{(\w+)\}", path)  # text, name, text, name, ...
    regex = ""
    for index, part in enumerate(parts):
        regex += f"(?P<{part}>[^/]+)" if index % 2 else re.escape(part)
    return re.compile(regex)


def read_headers(scope):
    return {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}


class App:
    # Browsers must not guess the content type, or show the app inside another website.
    safety_headers = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN"}

    def __init__(self, title="Gatelet app", version="1.0.0", docs=True, csp=True):
        """docs=False turns off /docs and /openapi.json.

        csp=False lets HTML pages run code in attributes, such as onclick="...".
        """
        self.title, self.version, self.docs, self.csp = title, version, docs, csp
        self.routes = []  # (method, path, function, parameters, needs login)
        self.by_depth = {}  # number of / in the path: the routes to try, in order
        self.tips = os.getenv("GATELET_TIPS") == "1"  # set by "gatelet run"
        self.tips_shown = set()
        self.hosts = allowed_hosts()

    def get(self, path, login=False):
        return self.route(path, "GET", login)

    def post(self, path, login=False):
        return self.route(path, "POST", login)

    def websocket(self, path):
        return self.route(path, "WEBSOCKET")

    def route(self, path, method, login=False):
        """Decorator that connects a URL to your function.

        With login=True a valid token is needed, and a parameter named "user"
        gets the user from that token.
        """
        if login:
            secret_key()  # stop now if it is missing, not at the first request

        def decorator(func):
            params = inspect.signature(func).parameters
            wants_user = login and "user" in params
            is_async = inspect.iscoroutinefunction(func)
            if method == "WEBSOCKET":
                if not is_async or not params:
                    raise TypeError(f"{func.__name__}: use 'async def' with 'ws' first")
                params = dict(list(params.items())[1:])  # skip ws
            if login:  # never take the user from the URL or the body
                params = {name: p for name, p in params.items() if name != "user"}
            for p in params.values():
                if p.annotation is not p.empty and p.annotation not in CONVERTERS:
                    raise TypeError(f"{func.__name__}: '{p.name}' must be str, int, float or bool")
            self.routes.append((method, path, func, params, login))
            self.by_depth.setdefault(path.count("/"), []).append(
                (method, to_pattern(path), func, params, login, wants_user, is_async)
            )
            return func

        return decorator

    async def handle(self, method, path, query, headers, body):
        """Return (status, data) for one request."""
        status, message = 404, "Not found"

        for route in self.by_depth.get(path.count("/"), ()):
            route_method, pattern, func, params, login, wants_user, is_async = route
            match = pattern.fullmatch(path)
            if not match or route_method == "WEBSOCKET":
                continue
            if route_method != method:
                status, message = 405, "Method not allowed"
                continue

            user = user_from(headers) if login else None
            if login and user is None:
                return 401, {"error": "Log in first"}
            raw = dict(parse_qsl(query, keep_blank_values=True))
            if method != "GET":
                raw.update(read_body(headers, body))
            raw.update(match.groupdict())
            args, errors = read_params(params, raw)
            if wants_user:
                args["user"] = user
            if errors:
                return 422, {"errors": errors}
            if is_async:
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
        if not is_known_host(headers, self.hosts) or not is_own_page(headers):
            return 403, None, None

        for method, pattern, func, params, *_ in self.by_depth.get(path.count("/"), ()):
            match = pattern.fullmatch(path)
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
        headers = read_headers(scope)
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

    async def respond(self, method, path, query, headers={}, body=b""):
        """Return (status, headers, bytes) and log the request."""
        start = time.perf_counter()
        if self.tips:
            query_count.set([0])
        status, reply_headers, reply = await self.build_response(
            method, path, query, headers, body
        )
        # The query string is not logged: it can hold passwords or tokens.
        ms = (time.perf_counter() - start) * 1000
        logger.info("%s %r %s %.1fms", method, path, status, ms)
        if self.tips:
            self.show_tip(method, path, ms, query_count.get()[0])
        reply_headers["Content-Length"] = str(len(reply))
        return status, {**reply_headers, **self.safety_headers}, reply

    def show_tip(self, method, path, ms, queries):
        """During development, point at a request that does too much work."""
        if queries >= MANY_QUERIES:
            tip = f"ran {queries} database queries. Get the rows with one query, using JOIN or IN"
        elif ms >= SLOW_MS:
            tip = f"took {ms:.0f}ms. Look for slow queries, large results, slow websites or AI"
        else:
            return
        if (method, path) not in self.tips_shown:
            self.tips_shown.add((method, path))
            logger.warning("Tip: %s %r %s", method, path, tip)

    async def build_response(self, method, path, query, headers, body):
        """A crash becomes a 500."""
        try:
            if not is_known_host(headers, self.hosts):
                status, data = 403, {"error": "Unknown host. Add it to ALLOWED_HOSTS"}
            elif method not in ("GET", "HEAD", "OPTIONS") and not is_own_page(headers):
                status, data = 403, {"error": "Refused: sent by another website"}
            else:
                status, data = await self.handle(method, path, query, headers, body)
            if isinstance(data, Html):
                reply_headers = {"Content-Type": "text/html; charset=utf-8"}
                if self.csp and data.nonce:
                    reply_headers["Content-Security-Policy"] = data.policy
                return status, reply_headers, data.encode()
            reply_headers = {"Content-Type": "application/json"}
            if status == 401:
                reply_headers["WWW-Authenticate"] = "Bearer"
            return status, reply_headers, json.dumps(data, default=str).encode()
        except BadBody as error:
            reply = json.dumps({"error": str(error)}).encode()
            return 400, {"Content-Type": "application/json"}, reply
        except Exception:
            logger.exception("Error while handling %s %r", method, path)
            return 500, {"Content-Type": "application/json"}, b'{"error": "Internal server error"}'

    async def __call__(self, scope, receive, send):
        """The standard async interface (ASGI), for production servers."""
        if scope["type"] == "websocket":
            return await self.asgi_websocket(scope, receive, send)
        if scope["type"] != "http":
            raise NotImplementedError("unsupported request type")

        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            body += event.get("body", b"")
            if len(body) > MAX_BODY or not event.get("more_body"):
                break
        if len(body) > MAX_BODY:
            status, headers, reply = 413, {}, b""
        else:
            status, headers, reply = await self.respond(
                scope["method"], scope["path"], scope["query_string"].decode("latin-1"),
                read_headers(scope), bytes(body),
            )
        headers = [(name.lower().encode(), value.encode()) for name, value in headers.items()]
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": reply})

    def run(self, host=None, port=None, threads=None):
        """Settings not given here come from HOST, PORT and THREADS."""
        host = host or os.getenv("HOST", "127.0.0.1")
        self.hosts = allowed_hosts(host)
        serve(
            self,
            host,
            int(port or os.getenv("PORT", 8000)),
            int(threads or os.getenv("THREADS", 20)),
        )
