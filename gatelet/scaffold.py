"""The "gatelet add" command: create a model, a view and a controller, or add AI or mail."""
import ast
import keyword
import re
import sys
from pathlib import Path

from .env import add_setting

DATABASE = '''\
"""The database your models use. Set DATABASE_URL or DB_* in .env."""
from gatelet.db import connect, url_from_env

db = connect(url_from_env("sqlite:///app.db"))
'''

# NAME and PLURAL are replaced. The controller is last, so its imports exist.
FILES = {
    "app/models/NAME.py": '''\
"""The PLURAL table. Works with the SQL databases."""
from app.database import db

PAGE_SIZE = 50
MAX_PAGE = 10_000

ID_COLUMN = {
    "sqlite": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "postgres": "SERIAL PRIMARY KEY",
    "mysql": "INT AUTO_INCREMENT PRIMARY KEY",
    "mssql": "INT IDENTITY PRIMARY KEY",
}


def create_table():
    columns = f"(id {ID_COLUMN[db.dialect]}, name VARCHAR(100) NOT NULL)"
    if db.dialect == "mssql":
        db.execute(f"IF OBJECT_ID('PLURAL') IS NULL CREATE TABLE PLURAL {columns}")
    else:
        db.execute(f"CREATE TABLE IF NOT EXISTS PLURAL {columns}")


def find_page(number=1):
    """One page, newest first. Reading a page is fast, also when the table is big."""
    skip = (min(max(number, 1), MAX_PAGE) - 1) * PAGE_SIZE
    if db.dialect == "mssql":
        part = f"OFFSET {skip} ROWS FETCH NEXT {PAGE_SIZE} ROWS ONLY"
    else:
        part = f"LIMIT {PAGE_SIZE} OFFSET {skip}"
    return db.all(f"SELECT id, name FROM PLURAL ORDER BY id DESC {part}")


def add(name):
    db.execute("INSERT INTO PLURAL (name) VALUES (?)", [name[:100]])


create_table()
''',
    "app/views/NAME.html": '''\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>PLURAL</title>
</head>
<body>
  <h1>PLURAL</h1>
  <p>$names</p>
  <form method="post" action="/api/PLURAL">
    <label>Name <input name="name" required maxlength="100"></label>
    <button>Add</button>
  </form>
</body>
</html>
''',
    "app/controllers/NAME_controller.py": '''\
"""What the PLURAL URLs do. They are connected in app/routes.py."""
from app.models import NAME as model
from app.views import page


def show():
    """A page that lists the newest PLURAL."""
    names = [row["name"] for row in model.find_page()]
    return page("NAME.html", names=", ".join(names) or "Nothing here yet")


def index(page_number: int = 1):
    """The PLURAL as JSON, 50 at a time."""
    return {"PLURAL": model.find_page(page_number)}


def create(name: str):
    """Save one."""
    model.add(name)
    return {"added": name}
''',
}

AI_FILES = {
    "prompt.py": '''\
"""Your AI prompts. Edit them, or add your own: nothing else needs to change.

Each dict below is one orchestration, and its name is the name you call.
Each entry in it is a level. Levels run from top to bottom, and each one reads the
visitor's text and the answers of the levels above it. The last answer is the result.

A level is a prompt, or a dict that also chooses who answers:

    "check": {
        "prompt": "Find mistakes.",
        "provider": "openai",       # claude, openai or deepseek
        "model": "gpt-6.2-sol",
    },

Without them, the level uses AI_PROVIDER from .env.
A name that starts with _ is not an orchestration.
"""

assistant = {
    "understand": "Say in one or two sentences what the person wants. Do not answer it yet.",
    "answer": "Answer the request. Be correct, clear and short.",
    "review": (
        "Check the earlier answer for mistakes and missing parts. "
        "Reply only with the final, corrected answer."
    ),
}

summary = {
    "summarize": "Summarize the text in at most three short sentences.",
}
''',
    "app/controllers/ai_controller.py": '''\
"""Runs the orchestrations in prompt.py."""
from gatelet import ai


def index():
    """List the orchestrations and their levels."""
    try:
        return {name: list(levels) for name, levels in ai.orchestrations().items()}
    except ai.AIError as error:
        return {"error": str(error)}


def run(name: str, text: str):
    """Run one orchestration on the text."""
    try:
        return ai.run(name, text)
    except ai.AIError as error:
        return {"error": str(error)}
''',
}
AI_IMPORT = "from app.controllers import ai_controller"
AI_ROUTES = '''\
app.get("/ai")(ai_controller.index)
# Each call costs money. Add login=True before others can open the app:
# app.post("/ai/{name}", login=True)
app.post("/ai/{name}")(ai_controller.run)'''

MAIL_FILES = {
    "app/controllers/mail_controller.py": '''\
"""Reads and sends mail with the account in .env."""
from gatelet import mail


def index(count: int = 10, unread: bool = False):
    """The newest mail in the inbox."""
    try:
        return {"messages": mail.read(count, unread)}
    except mail.MailError as error:
        return {"error": str(error)}


def send(to: str, subject: str, text: str):
    """Send one message."""
    try:
        mail.send(to, subject, text)
    except mail.MailError as error:
        return {"error": str(error)}
    return {"sent": to}
''',
}
MAIL_IMPORT = "from app.controllers import mail_controller"
MAIL_ROUTES = '''\
# Keep login=True: without it, anyone who opens the app can read your mail and send as you.
app.get("/mail", login=True)(mail_controller.index)
app.post("/mail", login=True)(mail_controller.send)'''

IMPORT = "from app.controllers import NAME_controller"
ROUTES = '''\
app.get("/PLURAL")(NAME_controller.show)
app.get("/api/PLURAL")(NAME_controller.index)
app.post("/api/PLURAL")(NAME_controller.create)'''


def plural_of(name):
    if name.endswith("s"):
        return name
    if re.search("[^aeiou]y$", name):
        return name[:-1] + "ies"
    return name + ("es" if name.endswith(("x", "ch", "sh")) else "s")


def connect_routes(text, import_line, routes):
    """Add the lines to routes.py, or return None if its shape is not the usual one."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    register = next((node for node in tree.body if getattr(node, "name", "") == "register"), None)
    if register is None or register.body[0].lineno == register.lineno:
        return None
    if [arg.arg for arg in register.args.args] != ["app"]:
        return None

    lines = text.splitlines()
    indent = " " * register.body[0].col_offset
    lines[register.end_lineno:register.end_lineno] = [indent + line for line in routes.splitlines()]
    imports = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
    if imports:
        place = imports[-1].end_lineno
    else:
        place = tree.body[0].end_lineno if ast.get_docstring(tree) else 0
    if place < register.end_lineno:  # an import below register() is not usual
        lines.insert(place, import_line)
        return "\n".join(lines) + "\n"
    return None


def write_files(files, import_line, routes):
    """Write new files and connect them in routes.py. Stops if a file exists."""
    routes_file = Path("app/routes.py")
    if not routes_file.is_file():
        sys.exit("There is no app/routes.py here. Go to your project folder first.")
    existing = [path for path in files if Path(path).exists()]
    if existing:
        sys.exit(f"Nothing was created. These files already exist: {', '.join(existing)}")
    if "app.database" in "".join(files.values()) and not Path("app/database.py").exists():
        files = {"app/database.py": DATABASE, **files}

    for path, text in files.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
        print(f"Created {path}")

    old = routes_file.read_text(encoding="utf-8-sig")
    new = connect_routes(old, import_line, routes)
    if new:
        routes_file.write_text(new, encoding="utf-8")
        print("Changed app/routes.py")
    else:
        print(f"\nAdd these lines to app/routes.py yourself:\n\n{import_line}\n{routes}")


def add_ai():
    """Create prompt.py and its API. Keeps a prompt.py that you already wrote."""
    files = {path: text for path, text in AI_FILES.items()
             if path != "prompt.py" or not Path(path).exists()}
    write_files(files, AI_IMPORT, AI_ROUTES)
    for name, value in (("AI_PROVIDER", "claude"), ("AI_ENGINE", "gatelet"),
                        ("ANTHROPIC_API_KEY", ""), ("OPENAI_API_KEY", ""),
                        ("DEEPSEEK_API_KEY", "")):
        add_setting(name, value)
    print("Changed .env\n\nNext:\n"
          '  pip install "gatelet[claude]"   (or openai, deepseek, langchain, langgraph)\n'
          "  Put your API key in .env, and edit your prompts in prompt.py\n"
          "  gatelet run, then try POST /ai/{name} in /docs")


def add_mail():
    """Create the mail API, for signed-in users only."""
    write_files(MAIL_FILES, MAIL_IMPORT, MAIL_ROUTES)
    for name, value in (("MAIL_PROVIDER", "gmail"), ("MAIL_ADDRESS", ""), ("MAIL_PASSWORD", ""),
                        ("OUTLOOK_CLIENT_ID", ""), ("RESEND_API_KEY", "")):
        add_setting(name, value)
    print("Changed .env\n\nNext:\n"
          "  Choose your mail app in .env, and fill in its settings. The guide lists them all\n"
          "  gatelet mail                    shows your newest mail\n"
          "  gatelet mail --to you@mail.com  sends a test message")


def add(name):
    """Create the files. Never replaces a file that exists."""
    name = name.strip().lower().replace("-", "_").replace(" ", "_")
    if name == "ai":
        return add_ai()
    if name == "mail":
        return add_mail()
    if not re.fullmatch("[a-z][a-z0-9_]*", name) or keyword.iskeyword(name):
        sys.exit("Use letters, numbers and _ in the name, such as: gatelet add product")

    def fill(text):
        return text.replace("NAME", name).replace("PLURAL", plural_of(name))

    files = {fill(path): fill(text) for path, text in FILES.items()}
    write_files(files, fill(IMPORT), fill(ROUTES))
    print(f"\nOpen /{plural_of(name)} for the page, or /docs for the APIs.")
