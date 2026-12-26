"""HTML pages: fill a template file with values, without letting them run as code."""
import os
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


NONCE = ("nonce", None)  # the place of the one-time code


class Link:
    """A link attribute with a value in it, which is checked each time."""

    def __init__(self, parts):
        self.parts = parts

    def fill(self, values):
        filled = "".join(values[p[1]] if type(p) is tuple else p for p in self.parts)
        return filled if is_safe_link(unescape(filled[1:-1])) else '"#"'


class Page:
    """A template, checked once and split into parts: text, (kind, name) or Link."""

    def __init__(self, file, text):
        self.file, self.parts = file, []
        end = 0
        for match in PIECE.finditer(text):
            self.add(text[end:match.start()])
            self.add_piece(match)
            end = match.end()
        self.add(text[end:])
        self.parts = join_text(self.parts)
        self.names = {part[1] for part in self.parts if type(part) is tuple and part[1]}
        for part in self.parts:
            if type(part) is Link:
                self.names |= {p[1] for p in part.parts if type(p) is tuple}

    def add(self, text):
        self.parts += split_names(text)

    def add_fixed(self, text, place):
        """A part of the page where a value could run as code."""
        if has_value(text):
            name = next(match for match in NAME.findall(text) if match != "$$")
            raise ValueError(f"{self.file}: {name} is not allowed {place}")
        self.add(text)

    def add_tag(self, tag):
        if tag.lower().startswith(CODE_TAGS):
            return self.add_fixed(tag, "in this tag")
        end = 0
        for match in ATTRIBUTE.finditer(tag):
            name, equals, quoted = match.groups()
            self.add_fixed(tag[end:match.start()], "without quotes around it")
            self.add_fixed(name, "as a name")
            self.parts.append(equals)
            self.add_attribute(name.lower(), quoted)
            end = match.end()
        self.add_fixed(tag[end:], "without quotes around it")

    def add_attribute(self, name, quoted):
        if name.startswith("on") or name in CODE_ATTRIBUTES:
            self.add_fixed(quoted, f"in {name}")
        elif name in LINKS and has_value(quoted):
            self.parts.append(Link(split_names(quoted)))
        else:
            self.add(quoted)

    def add_piece(self, match):
        if match["comment"]:
            return self.add_fixed(match["comment"], "in a comment")
        if match["broken"]:
            return self.add_fixed(match["broken"], "in a tag that is not complete")
        if match["tag"]:
            return self.add_tag(match["tag"])
        tag, kind = match["open"], match["kind"].lower()
        if kind == "script":
            self.parts += [tag[:7], NONCE]
            tag = tag[7:]
        self.add_fixed(tag, "in this tag")
        self.add_fixed(match["code"], f"in <{kind}>")

    def fill(self, values):
        safe = {name: escape(str(values[name])) for name in self.names}
        nonce = secrets.token_urlsafe(16)
        result = []
        for part in self.parts:
            if type(part) is str:
                result.append(part)
            elif type(part) is Link:
                result.append(part.fill(safe))
            elif part is NONCE:
                result.append(f' nonce="{nonce}"')
            else:
                result.append(safe[part[1]])
        page = Html("".join(result))
        page.nonce = nonce
        return page


pages = {}  # full path: (time and size of the file, Page)


def split_names(text):
    """Split text into plain text and ("value", name)."""
    parts, end = [], 0
    for match in Template.pattern.finditer(text):
        name = match["named"] or match["braced"]
        if match["invalid"] is not None:
            Template(text).substitute()  # raises the error that names the line
        parts += [text[end:match.start()], ("value", name) if name else "$"]
        end = match.end()
    return parts + [text[end:]]


def join_text(parts):
    """Join plain text that stands side by side."""
    joined = []
    for part in parts:
        if type(part) is str and joined and type(joined[-1]) is str:
            joined[-1] += part
        else:
            joined.append(part)
    return joined


def render(file, **values):
    """Replace $name in the file. User input in a value cannot run as code."""
    path = os.path.abspath(file)
    info = os.stat(path)
    version = (info.st_mtime_ns, info.st_size)
    known, page = pages.get(path, (None, None))
    if known != version:  # new, or changed since the last time
        page = Page(file, Path(path).read_text(encoding="utf-8"))
        pages[path] = version, page
    return page.fill(values)
