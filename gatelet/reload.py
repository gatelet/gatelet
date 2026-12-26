"""Restart the app when a file in the project changes (development only)."""
import os
import signal
import subprocess
import sys
import time

WATCHED = (".py", ".html", ".env")
SKIPPED = {"__pycache__", "node_modules", "venv", "env"}


def snapshot(root="."):
    """Return {file: time of the last change} for the project's own files."""
    files, folders = {}, [root]
    while folders:
        try:
            with os.scandir(folders.pop()) as entries:
                entries = list(entries)
            if any(entry.name == "pyvenv.cfg" for entry in entries):
                continue  # a virtual environment holds thousands of files
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in SKIPPED and not entry.name.startswith("."):
                        folders.append(entry.path)
                elif entry.name.endswith(WATCHED):
                    try:
                        files[os.path.normpath(entry.path)] = entry.stat().st_mtime_ns
                    except OSError:
                        pass  # deleted a moment ago
        except OSError:
            pass  # a folder that is deleted, or that we may not read
    return files


def run_with_reload(command, env, check=lambda files: None):
    """Run the command, and start it again after every change.

    check gets the files at the start, and later only the changed ones.
    """
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    before = snapshot()
    check(before)
    process = subprocess.Popen(command, env=env)
    try:
        while True:
            time.sleep(0.5)
            now = snapshot()
            if now != before:
                changed = [file for file in now if now[file] != before.get(file)]
                before = now
                print("Code changed, restarting", flush=True)
                check(changed)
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
