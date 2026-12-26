"""Read settings from a .env file into the environment."""
import os
import re
from pathlib import Path


def read_text(file):
    data = file.read_bytes()
    # Windows PowerShell can save files as UTF-16
    utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    return data.decode("utf-16" if utf16 else "utf-8-sig")


def parse_value(value):
    if re.match(r"\s+#", value):  # only a comment
        return ""
    value = value.strip()
    if value[:1] in ('"', "'"):
        end = value.find(value[0], 1)
        if end > 0:
            return value[1:end]
    return value.split(" #")[0].rstrip()  # drop a trailing comment


def load_env(path=".env"):
    """Variables already set in the system win over the file."""
    file = Path(path)
    if not file.is_file():
        return

    for line in read_text(file).splitlines():
        line = line.strip().removeprefix("export ")
        if line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), parse_value(value))


def add_setting(name, value, path=".env"):
    """Add a setting to the file. Returns False if it already has a value there."""
    file = Path(path)
    text = read_text(file) if file.is_file() else ""
    line = re.search(rf"^[ \t]*(?:export )?[ \t]*{name}[ \t]*=(.*)$", text, re.MULTILINE)
    if line and parse_value(line[1]):
        return False
    if line:  # "NAME=" without a value
        text = f"{text[:line.start()]}{name}={value}{text[line.end():]}"
    else:
        text += ("\n" if text and not text.endswith("\n") else "") + f"{name}={value}\n"
    file.write_bytes(text.encode())
    return True
