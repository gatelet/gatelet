"""An async development server built from the standard library."""
import asyncio
import errno
import os
import re
import socket
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from urllib.parse import unquote, urlsplit

from .body import MAX_BODY
from .logs import logger
from .websocket import Connection, WebSocket, accept_key

TIMEOUT = 10  # seconds to receive a request
PORT_TRIES = 20


async def read_request(reader):
    """Read one request and return (method, path, query, headers, body)."""
    head = await reader.readuntil(b"\r\n\r\n")
    request_line, *header_lines = head.decode("latin-1").split("\r\n")
    method, target, _version = request_line.split(" ")
    if not re.fullmatch("[A-Z]+", method):  # a line break here could fake a log line
        raise ValueError("bad method")

    headers = {}
    for line in header_lines:
        name, _, value = line.partition(":")
        headers[name.lower()] = value.strip()

    length = int(headers.get("content-length", 0))
    if not 0 <= length <= MAX_BODY:
        raise ValueError("bad body size")
    body = await reader.readexactly(length)

    url = urlsplit(target)
    return method, unquote(url.path), url.query, headers, body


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
    try:
        try:
            request = await asyncio.wait_for(read_request(reader), TIMEOUT)
        except (ValueError, asyncio.IncompleteReadError,
                asyncio.LimitOverrunError, asyncio.TimeoutError):
            reply = b'{"error": "Bad request"}'
            status, reply_headers = 400, {
                "Content-Type": "application/json", "Content-Length": str(len(reply)),
            }
        else:
            method, path, query, headers, body = request
            if is_websocket(method, headers):
                return await handle_websocket(app, reader, writer, path, query, headers)
            status, reply_headers, reply = await app.respond(method, path, query, headers, body)

        lines = [f"HTTP/1.1 {status} {HTTPStatus(status).phrase}"]
        lines += [f"{name}: {value}" for name, value in reply_headers.items()]
        head = "\r\n".join([*lines, "Connection: close", "", ""])
        writer.write(head.encode() + reply)
        await writer.drain()
    except ConnectionError:
        pass  # the client went away
    finally:
        writer.close()


def is_free(host, port):
    for family, kind, _, _, address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        with socket.socket(family, kind) as probe:
            if os.name == "posix":  # allow a port that was closed a moment ago
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(address)
            except OSError as error:
                if error.errno in (errno.EADDRINUSE, errno.EACCES):
                    return False
                raise
    return True


def free_port(host, port):
    """Return this port, or the next free one if another program uses it."""
    for number in range(port, min(port + PORT_TRIES, 65536)):
        if is_free(host, number):
            if number != port:
                print(f"Port {port} is not available, using {number} instead", flush=True)
            return number
    raise SystemExit(f"No free port found from {port} to {number}. Try another one with --port.")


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
