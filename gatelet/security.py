"""Checks that stop other websites from using your app through a visitor's browser."""
import os
from urllib.parse import urlsplit

LOCAL = {"localhost", "127.0.0.1", "::1"}


def host_name(text):
    """The name in "name:port", or None if it is not valid."""
    try:
        return urlsplit(f"//{text}").hostname
    except ValueError:
        return None


def allowed_hosts(address=None):
    """The names this app answers to, or None for any name.

    An app on your own computer answers only to local names. Without this, a
    website could point its own name at 127.0.0.1 and read the app's data.
    """
    extra = {name.strip().lower() for name in os.getenv("ALLOWED_HOSTS", "").split(",")} - {""}
    if "*" in extra or not (extra or address in LOCAL):
        return None
    return extra | LOCAL


def is_known_host(headers, allowed):
    if allowed is None or "host" not in headers:  # browsers always send a host
        return True
    name = host_name(headers["host"])
    return name in allowed or (name or "").endswith(".localhost")


def is_own_page(headers):
    """False if a page on another website made the browser send this."""
    site = headers.get("sec-fetch-site")
    if site:
        return site in ("same-origin", "none")
    origin = headers.get("origin")  # older browsers; other programs send neither
    try:
        return not origin or urlsplit(origin).netloc == headers.get("host")
    except ValueError:
        return False
