"""Gatelet: a tiny web framework that needs only Python."""
import os

from .env import load_env
from .logs import setup_logging
from .secrets import load_secrets

# Priority: system variables, then cloud secrets, then .env
system_names = set(os.environ)
load_env()
load_secrets(keep=system_names)
setup_logging()

from .app import App
from .views import render

__all__ = ["App", "render", "load_env", "load_secrets"]
