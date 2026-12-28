"""Build the website into site/build/. Needs: pip install markdown"""
import os
import re
import shutil
from pathlib import Path

import markdown

SITE = Path(__file__).parent
OUT = SITE / "build"
URL = "https://gatelet.github.io/"
INDEXNOW_KEY = "c089efdf939e9e99db839d35019e2a6f"  # public: proves to Bing that we own the site
PAGES = ["", "docs.html", "ai.html", "mail.html", "compare.html"]


def add_repo_link(html):
    """GitHub sets GITHUB_REPOSITORY (owner/name). Without it, no link."""
    repo = os.getenv("GITHUB_REPOSITORY", "")
    url = f"https://github.com/{repo}"
    return re.sub(
        r"<!--repo:(.*?)-->", lambda m: m[1].replace("{url}", url) if repo else "", html
    )


def build_page(source, path, **text):
    """Turn a file in docs/ into a page. `text` fills the {names} in the template."""
    content = (SITE.parent / "docs" / source).read_text(encoding="utf-8")
    md = markdown.Markdown(extensions=["fenced_code", "tables", "toc", "sane_lists"])
    content = md.convert(content)
    content = content.replace("<table>", '<div class="scroll"><table>')
    content = content.replace("</table>", "</table></div>")

    page = (SITE / "docs.template.html").read_text(encoding="utf-8")
    for name, value in {"path": path, **text}.items():
        page = page.replace("{" + name + "}", value)
    page = page.replace("<!--toc-->", md.toc).replace("<!--content-->", content)
    (OUT / path).write_text(add_repo_link(page), encoding="utf-8")


def write_crawler_files():
    """Files that help search engines and coding assistants find every page."""
    urls = "".join(f"<url><loc>{URL}{page}</loc></url>\n" for page in PAGES)
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n",
        encoding="utf-8",
    )
    (OUT / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {URL}sitemap.xml\n", encoding="utf-8"
    )
    (OUT / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY, encoding="utf-8")
    shutil.copy(SITE / "llms.txt", OUT / "llms.txt")
    for name in ("guide.md", "ai.md", "mail.md", "compare.md"):
        shutil.copy(SITE.parent / "docs" / name, OUT / name)


def main():
    OUT.mkdir(exist_ok=True)
    build_page(
        "guide.md",
        "docs.html",
        title="Gatelet guide: install, routes, login and databases",
        description="How to install the Gatelet Python web framework and use routes, "
        "Swagger docs, login, WebSockets, databases and settings.",
        heading="Gatelet guide",
        intro="From install to a running app, with every setting.",
    )
    build_page(
        "ai.md",
        "ai.html",
        title="Chain AI prompts in Python with Claude, OpenAI or DeepSeek",
        description="Write levels of prompts in one Python file and get an API for them. "
        "Works with Claude, OpenAI, DeepSeek, Ollama, LangChain and LangGraph.",
        heading="Chain AI prompts in Python",
        intro="Write the prompts in one file. Choose Claude, OpenAI, DeepSeek or your own model.",
    )
    build_page(
        "mail.md",
        "mail.html",
        title="Read and send email in Python: Gmail, Outlook and IMAP",
        description="Read and send email from a Python app with Gmail, Outlook, Yahoo, "
        "iCloud, Zoho, Resend or any IMAP mailbox. The settings for each one.",
        heading="Read and send email in Python",
        intro="The settings for Gmail, Outlook, Yahoo, iCloud, Zoho, Resend and other mail apps.",
    )
    build_page(
        "compare.md",
        "compare.html",
        title="Gatelet vs Flask, FastAPI and Bottle",
        description="Gatelet compared with Flask, FastAPI and Bottle: packages, size, "
        "features, what is missing, and which one to use.",
        heading="Gatelet, Flask, FastAPI and Bottle compared",
        intro="What each one includes, how big it is, and when to choose another.",
    )

    home = (SITE / "index.html").read_text(encoding="utf-8")
    (OUT / "index.html").write_text(add_repo_link(home), encoding="utf-8")
    shutil.copy(SITE / "style.css", OUT / "style.css")
    write_crawler_files()
    print("Built", OUT)


if __name__ == "__main__":
    main()
