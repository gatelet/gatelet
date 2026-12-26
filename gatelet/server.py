"""An async development server built from the standard library."""
import asyncio
import re
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from urllib.parse import unquote, urlsplit

from .body import MAX_BODY
from .logs import logger
from .ports import free_port
from .websocket import Connection, WebSocket, accept_key

TIMEOUT = 10  # seconds to receive a request, or to wait for the next one


async def read_request(reader):
    """Read one request and return (method, path, query, headers, body, keep the connection).

    The next request starts where this one ends, so an unclear length is refused.
    """
    head = await reader.readuntil(b"\r\n\r\n")
    request_line, *header_lines = head.decode("latin-1").split("\r\n")
    method, target, version = request_line.split(" ")
    if not re.fullmatch("[A-Z]+", method):  # a line break here could fake a log line
        raise ValueError("bad method")
    if version not in ("HTTP/1.0", "HTTP/1.1"):
        raise ValueError("bad version")

    headers = {}
    for line in header_lines[:-2]:  # the last two are empty
        name, colon, value = line.partition(":")
        name = name.lower()
        if not colon or not name or re.search(r"\s", name) or "\n" in value or "\r" in value:
            raise ValueError("bad header")
        if name in headers and name in ("content-length", "host"):
            raise ValueError("header sent twice")
        headers[name] = value.strip()

    length = headers.get("content-length", "0")
    if not re.fullmatch("[0-9]{1,10}", length) or int(length) > MAX_BODY:
        raise ValueError("bad body size")
    if "transfer-encoding" in headers:
        raise ValueError("body without a length")
    body = await reader.readexactly(int(length)) if length != "0" else b""

    url = urlsplit(target)
    keep = version == "HTTP/1.1" and "close" not in headers.get("connection", "").lower()
    return method, unquote(url.path), url.query, headers, body, keep


def is_websocket(method, headers):
    return (
        method == "GET"
        and headers.get("upgrade", "").lower() == "websocket"
        and "upgrade" in headers.get("connection", "").lower()
        and headers.get("sec-websocket-version") == "13"
        and "sec-websocket-key" in headers
    )


async def handle_websocket(app, reader, writer, path, query, headers):
    status, func, args = app.match_websocket(path, query, headers)
    logger.info("WEBSOCKET %r %s", path, status)
    if status != 101:
        writer.write(
            f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n"
            "Content-Length: 0\r\nConnection: close\r\n\r\n".encode()
        )
        return await writer.drain()

    writer.write(
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept_key(headers['sec-websocket-key'])}\r\n\r\n".encode()
    )
    await writer.drain()

    connection = Connection(reader, writer)
    ws = WebSocket(connection.receive, connection.send, connection.close)
    await app.run_websocket(func, ws, args)
    await connection.finish()


async def handle_client(app, reader, writer):
    """Answer requests until the client leaves. One connection can carry many."""
    try:
        while await handle_request(app, reader, writer):
            pass
    except (ConnectionError, asyncio.TimeoutError):
        pass  # the client went away, or sent nothing for a while
    finally:
        writer.close()


async def handle_request(app, reader, writer):
    """Answer one request. Returns True if the connection stays open."""
    try:
        request = await asyncio.wait_for(read_request(reader), TIMEOUT)
    except (ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
        if isinstance(error, asyncio.IncompleteReadError) and not error.partial:
            return False  # closed between two requests
        method, keep, reply = "", False, b'{"error": "Bad request"}'
        status, reply_headers = 400, {
            "Content-Type": "application/json", "Content-Length": str(len(reply)),
        }
    else:
        method, path, query, headers, body, keep = request
        if is_websocket(method, headers):
            await handle_websocket(app, reader, writer, path, query, headers)
            return False
        status, reply_headers, reply = await app.respond(method, path, query, headers, body)

    lines = [f"HTTP/1.1 {status} {HTTPStatus(status).phrase}"]
    lines += [f"{name}: {value}" for name, value in reply_headers.items()]
    head = "\r\n".join([*lines, f"Connection: {'keep-alive' if keep else 'close'}", "", ""])
    writer.write(head.encode() + (b"" if method == "HEAD" else reply))
    await writer.drain()
    return keep


async def main(app, host, port, threads):
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(threads))
    server = await asyncio.start_server(
        lambda reader, writer: handle_client(app, reader, writer), host, port
    )
    print(f"Running on http://{host}:{port}  (Ctrl+C to stop)")
    if app.docs:
        print(f"API docs on http://{host}:{port}/docs", flush=True)
    try:
        await asyncio.Event().wait()  # run until Ctrl+C
    finally:
        server.close()  # don't wait for open WebSockets


def serve(app, host, port, threads):
    port = free_port(host, port)
    try:
        asyncio.run(main(app, host, port, threads))
    except KeyboardInterrupt:
        print("\nStopped")
