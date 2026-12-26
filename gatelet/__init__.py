"""Gatelet: a tiny web framework that needs only Python."""
import os

from .env import load_env
from .logs import setup_logging
from .secrets import load_secrets

# Priority: system variables, then cloud secrets, then .env
system_env = dict(os.environ)
load_env()
load_secrets(keep=set(system_env))
setup_logging()

from .app import App
from .auth import check_password, hash_password, make_token, read_token
from .views import render

__all__ = [
    "App", "render", "load_env", "load_secrets",
    "hash_password", "check_password", "make_token", "read_token",
]
