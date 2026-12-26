"""Restart the app when a file in the project changes (development only)."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

WATCHED = (".py", ".html", ".env")
SKIPPED = {"__pycache__", "node_modules", "venv", "env"}


def snapshot(root="."):
    """Return {file: time of the last change} for the project's own files."""
    files = {}
    for folder, subfolders, names in os.walk(root):
        subfolders[:] = [f for f in subfolders if f not in SKIPPED and not f.startswith(".")]
        for name in names:
            if name.endswith(WATCHED):
                file = Path(folder, name)
                try:
                    files[str(file)] = file.stat().st_mtime_ns
                except OSError:
                    pass  # deleted a moment ago
    return files


def run_with_reload(command, env):
    """Run the command, and start it again after every change."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    before = snapshot()
    process = subprocess.Popen(command, env=env)
    try:
        while True:
            time.sleep(0.5)
            now = snapshot()
            if now != before:
                before = now
                print("Code changed, restarting", flush=True)
                process.terminate()
                process.wait()
                process = subprocess.Popen(command, env=env)
    except KeyboardInterrupt:
        pass  # Ctrl+C reaches the app too, and it stops by itself
    finally:
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait()
