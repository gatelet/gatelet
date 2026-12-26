"""Views: how the result is shown."""
from pathlib import Path

from gatelet import render

FOLDER = Path(__file__).parent


def hello_page(name, message):
    return render(FOLDER / "hello.html", name=name, message=message)
