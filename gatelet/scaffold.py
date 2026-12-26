"""The "gatelet add" command: create a model, a view and a controller together."""
import ast
import keyword
import re
import sys
from pathlib import Path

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


def add(name):
    """Create the files. Never replaces a file that exists."""
    name = name.strip().lower().replace("-", "_").replace(" ", "_")
    if not re.fullmatch("[a-z][a-z0-9_]*", name) or keyword.iskeyword(name):
        sys.exit("Use letters, numbers and _ in the name, such as: gatelet add product")
    routes_file = Path("app/routes.py")
    if not routes_file.is_file():
        sys.exit("There is no app/routes.py here. Go to your project folder first.")

    def fill(text):
        return text.replace("NAME", name).replace("PLURAL", plural_of(name))

    files = {fill(path): fill(text) for path, text in FILES.items()}
    existing = [path for path in files if Path(path).exists()]
    if existing:
        sys.exit(f"Nothing was created. These files already exist: {', '.join(existing)}")
    if not Path("app/database.py").exists():
        files = {"app/database.py": DATABASE, **files}

    for path, text in files.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")
        print(f"Created {path}")

    old = routes_file.read_text(encoding="utf-8-sig")
    new = connect_routes(old, fill(IMPORT), fill(ROUTES))
    if new:
        routes_file.write_text(new, encoding="utf-8")
        print("Changed app/routes.py")
    else:
        print(f"\nAdd these lines to app/routes.py yourself:\n\n{fill(IMPORT)}\n{fill(ROUTES)}")
    print(f"\nOpen /{plural_of(name)} for the page, or /docs for the APIs.")
