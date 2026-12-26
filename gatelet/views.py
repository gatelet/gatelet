"""HTML pages: fill a template file with values, without letting them run as code."""
import re
import secrets
from html import escape, unescape
from pathlib import Path
from string import Template

NAME = re.compile(r"\$(?:\$|\w+|\{\w+\})")  # $name, ${name}, or $$ for a dollar sign
TAG_REST = r"""(?:"[^"]*"|'[^']*'|[^'">])*"""
PIECE = re.compile(
    r"(?P<comment><!--[\s\S]*?(?:-->|\Z))"
    rf"|(?P<open><(?P<kind>script|style)\b{TAG_REST}>)(?P<code>[\s\S]*?)(?=</(?P=kind)|\Z)"
    rf"|(?P<tag></?[a-z]{TAG_REST}>)"
    r"|(?P<broken></?(?:[a-z]|\$[\w{])[\s\S]*)",  # no closing quote or >, or a value as the tag
    re.IGNORECASE,
)
ATTRIBUTE = re.compile(r"""([^\s"'<>/=]+)(\s*=\s*)("[^"]*"|'[^']*')""")
LINKS = {"href", "src", "action", "formaction", "xlink:href", "poster", "cite", "ping"}
CODE_ATTRIBUTES = {"style", "srcdoc", "srcset"}
CODE_TAGS = ("<script", "<base", "<object", "<embed", "<link")
SAFE_SCHEMES = {"http", "https", "mailto", "tel"}


class Html(str):
    """Text that should be sent to the browser as a web page."""

    nonce = None  # only scripts that carry this one-time code may run

    @property
    def policy(self):
        """The Content-Security-Policy header."""
        return (
            f"script-src 'nonce-{self.nonce}' 'strict-dynamic'; "
            "object-src 'none'; base-uri 'self'"
        )


def is_safe_link(link):
    """False for links that run code, such as javascript:..."""
    link = re.sub(r"[\x00-\x20]", "", link).lower()  # browsers skip these characters
    scheme = re.match(r"([^/?#:]*):", link)
    return not scheme or scheme[1] in SAFE_SCHEMES


def has_value(text):
    return any(match != "$$" for match in NAME.findall(text))


class Page:
    def __init__(self, file, values):
        self.file, self.nonce = file, secrets.token_urlsafe(16)
        self.values = {name: escape(str(value)) for name, value in values.items()}

    def fill(self, text):
        return Template(text).substitute(self.values)

    def fixed(self, text, place):
        """A part of the page where a value could run as code."""
        if has_value(text):
            name = next(match for match in NAME.findall(text) if match != "$$")
            raise ValueError(f"{self.file}: {name} is not allowed {place}")
        return Template(text).substitute()

    def fill_tag(self, tag):
        if tag.lower().startswith(CODE_TAGS):
            return self.fixed(tag, "in this tag")
        result, end = "", 0
        for match in ATTRIBUTE.finditer(tag):
            name, equals, quoted = match.groups()
            result += self.fixed(tag[end:match.start()], "without quotes around it")
            result += self.fixed(name, "as a name") + equals + self.fill_attribute(name.lower(), quoted)
            end = match.end()
        return result + self.fixed(tag[end:], "without quotes around it")

    def fill_attribute(self, name, quoted):
        if name.startswith("on") or name in CODE_ATTRIBUTES:
            return self.fixed(quoted, f"in {name}")
        filled = self.fill(quoted)
        if name in LINKS and has_value(quoted) and not is_safe_link(unescape(filled[1:-1])):
            return '"#"'
        return filled

    def fill_piece(self, match):
        if match["comment"]:
            return self.fixed(match["comment"], "in a comment")
        if match["broken"]:
            return self.fixed(match["broken"], "in a tag that is not complete")
        if match["tag"]:
            return self.fill_tag(match["tag"])
        tag, kind = self.fixed(match["open"], "in this tag"), match["kind"]
        if kind.lower() == "script":
            tag = f'{tag[:7]} nonce="{self.nonce}"{tag[7:]}'
        return tag + self.fixed(match["code"], f"in <{kind.lower()}>")

    def build(self, text):
        result, end = "", 0
        for match in PIECE.finditer(text):
            result += self.fill(text[end:match.start()]) + self.fill_piece(match)
            end = match.end()
        page = Html(result + self.fill(text[end:]))
        page.nonce = self.nonce
        return page


def render(file, **values):
    """Replace $name in the file. User input in a value cannot run as code."""
    return Page(file, values).build(Path(file).read_text(encoding="utf-8"))
