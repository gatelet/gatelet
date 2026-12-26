"""Gatelet: a tiny web framework that needs only Python."""
import os
from importlib import import_module
from typing import TYPE_CHECKING

from .env import load_env
from .logs import setup_logging
from .secrets import load_secrets

# Priority: system variables, then cloud secrets, then .env
system_env = dict(os.environ)
load_env()
load_secrets(keep=set(system_env))
setup_logging()

if TYPE_CHECKING:  # so that editors know the names below
    from .app import App
    from .auth import check_password, hash_password, make_token, read_token
    from .views import render

__all__ = [
    "App", "render", "load_env", "load_secrets",
    "hash_password", "check_password", "make_token", "read_token",
]

PLACES = {
    "App": "app", "render": "views",
    "hash_password": "auth", "check_password": "auth", "make_token": "auth", "read_token": "auth",
}


def __getattr__(name):
    """Load a part when it is first used, so commands start fast and use less memory."""
    if name not in PLACES:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value = getattr(import_module(f".{PLACES[name]}", __name__), name)
    return value
