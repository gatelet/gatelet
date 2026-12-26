"""Build the website into site/build/. Needs: pip install markdown"""
import os
import re
import shutil
from pathlib import Path

import markdown

SITE = Path(__file__).parent
OUT = SITE / "build"


def add_repo_link(html):
    """GitHub sets GITHUB_REPOSITORY (owner/name). Without it, no link."""
    repo = os.getenv("GITHUB_REPOSITORY", "")
    url = f"https://github.com/{repo}"
    return re.sub(
        r"<!--repo:(.*?)-->", lambda m: m[1].replace("{url}", url) if repo else "", html
    )


def main():
    OUT.mkdir(exist_ok=True)
    guide = (SITE.parent / "docs" / "guide.md").read_text(encoding="utf-8")
    md = markdown.Markdown(extensions=["fenced_code", "tables", "toc", "sane_lists"])
    content = md.convert(guide)
    content = content.replace("<table>", '<div class="scroll"><table>')
    content = content.replace("</table>", "</table></div>")

    page = (SITE / "docs.template.html").read_text(encoding="utf-8")
    page = page.replace("<!--toc-->", md.toc).replace("<!--content-->", content)
    (OUT / "docs.html").write_text(add_repo_link(page), encoding="utf-8")

    home = (SITE / "index.html").read_text(encoding="utf-8")
    (OUT / "index.html").write_text(add_repo_link(home), encoding="utf-8")
    shutil.copy(SITE / "style.css", OUT / "style.css")
    print("Built", OUT)


if __name__ == "__main__":
    main()
