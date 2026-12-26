"""WebSocket support (RFC 6455), using only the standard library."""
import asyncio
import base64
import hashlib

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"  # fixed by the standard
MAX_MESSAGE = 1_000_000  # bytes
CONTINUE, TEXT, BINARY, CLOSE, PING, PONG = 0, 1, 2, 8, 9, 10


class WebSocket:
    """What your function receives. Works with any transport."""

    def __init__(self, receive, send, close):
        self.receive = receive  # returns str, bytes, or None when closed
        self.send = send  # takes str or bytes
        self.close = close

    async def __aiter__(self):
        while (message := await self.receive()) is not None:
            yield message


def accept_key(key):
    digest = hashlib.sha1((key + GUID).encode()).digest()
    return base64.b64encode(digest).decode()


class ProtocolError(Exception):
    def __init__(self, code=1002):
        self.code = code


class Connection:
    """Reads and writes WebSocket frames for the built-in server."""

    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.lock = asyncio.Lock()  # one writer at a time
        self.closed = False  # we have sent a close frame
        self.peer_closed = False

    async def write_frame(self, opcode, data):
        size = len(data)
        if size < 126:
            head = bytes([0x80 | opcode, size])
        elif size < 65536:
            head = bytes([0x80 | opcode, 126]) + size.to_bytes(2, "big")
        else:
            head = bytes([0x80 | opcode, 127]) + size.to_bytes(8, "big")
        async with self.lock:
            self.writer.write(head + data)
            await self.writer.drain()

    async def read_frame(self):
        first, second = await self.reader.readexactly(2)
        final, opcode, size = first & 0x80, first & 0x0F, second & 0x7F

        # Browsers must mask; we support no extensions.
        if first & 0x70 or not second & 0x80:
            raise ProtocolError()
        if opcode >= CLOSE and (not final or size > 125):
            raise ProtocolError()
        if size == 126:
            size = int.from_bytes(await self.reader.readexactly(2), "big")
        elif size == 127:
            size = int.from_bytes(await self.reader.readexactly(8), "big")
        if size > MAX_MESSAGE:
            raise ProtocolError(1009)

        mask = await self.reader.readexactly(4)
        data = await self.reader.readexactly(size)
        key = (mask * (size // 4 + 1))[:size]
        plain = int.from_bytes(data, "big") ^ int.from_bytes(key, "big")
        return final, opcode, plain.to_bytes(size, "big")

    async def read_message(self):
        kind, parts = None, bytearray()  # stays fast with many small pieces
        while True:
            final, opcode, data = await self.read_frame()

            if opcode == CLOSE:
                self.peer_closed = True
                await self.close()
                return None
            if opcode == PING:
                if not self.closed:
                    await self.write_frame(PONG, data)
                continue
            if opcode == PONG:
                continue

            if opcode in (TEXT, BINARY) and kind is None:
                kind = opcode
            elif not (opcode == CONTINUE and kind is not None):
                raise ProtocolError()

            parts += data
            if len(parts) > MAX_MESSAGE:
                raise ProtocolError(1009)
            if final:
                return parts.decode() if kind == TEXT else bytes(parts)

    async def receive(self):
        if self.peer_closed:
            return None
        try:
            return await self.read_message()
        except ProtocolError as error:
            await self.close(error.code)
        except UnicodeDecodeError:
            await self.close(1007)
        except (ConnectionError, asyncio.IncompleteReadError):
            self.closed = True
        self.peer_closed = True
        return None

    async def send(self, message):
        if self.closed:
            raise ConnectionError("WebSocket is closed")
        if isinstance(message, str):
            await self.write_frame(TEXT, message.encode())
        else:
            await self.write_frame(BINARY, message)

    async def close(self, code=1000):
        if self.closed:
            return
        self.closed = True
        try:
            await self.write_frame(CLOSE, code.to_bytes(2, "big"))
        except ConnectionError:
            pass

    async def finish(self):
        """Wait briefly for the client to confirm the close."""
        async def drain():
            while await self.receive() is not None:
                pass

        try:
            await asyncio.wait_for(drain(), 1)
        except asyncio.TimeoutError:
            pass
