"""HTML pages: fill a template file with values."""
from html import escape
from pathlib import Path
from string import Template


class Html(str):
    """Text that should be sent to the browser as a web page."""


def render(file, **values):
    """Replace $name in the file. Values are escaped, so user input is safe."""
    text = Path(file).read_text(encoding="utf-8")
    safe = {name: escape(str(value)) for name, value in values.items()}
    return Html(Template(text).substitute(safe))
