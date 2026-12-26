"""Find a free port."""
import errno
import os
import socket

PORT_TRIES = 20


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
