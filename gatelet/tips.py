"""Speed tips: find code that will be slow. "gatelet run" shows them while you work.

The code is only read, never run. Put "# tip: ok" on a line to hide its tip.
"""
import ast
import re
from pathlib import Path

HIDE = "# tip: ok"
READS = {"all", "one"}
QUERIES = READS | {"execute", "transaction"}
WAITS = {  # calls that stop an async function, and with it every other request
    "time.sleep": "await asyncio.sleep()",
    "requests.get": "", "requests.post": "", "requests.put": "", "requests.delete": "",
    "requests.request": "", "urllib.request.urlopen": "", "urlopen": "", "open": "",
    "subprocess.run": "", "hash_password": "",
    "ai.run": "", "mail.read": "", "mail.send": "", "check_password": "",
}


def dotted(node):
    """ "db.all" for the code db.all, or "" if it is something else."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        start = dotted(node.value)
        return start and f"{start}.{node.attr}"
    return ""


class Finder(ast.NodeVisitor):
    def __init__(self):
        self.tips = []  # (line, text)
        self.databases, self.transactions = {"db"}, {"tx"}
        self.models, self.model_functions = set(), set()
        self.function, self.in_loop = None, False
        self.awaited = set()

    def tip(self, node, text):
        self.tips.append((node.lineno, text))

    # What the names in this file mean

    def visit_ImportFrom(self, node):
        module = node.module or ""
        for alias in node.names:
            if module == "app.models":
                self.models.add(alias.asname or alias.name)
            elif module.startswith("app.models."):
                self.model_functions.add(alias.asname or alias.name)

    def visit_Assign(self, node):
        if isinstance(node.value, ast.Call) and dotted(node.value.func) == "connect":
            self.databases |= {dotted(target) for target in node.targets} - {""}
        self.generic_visit(node)

    def visit_With(self, node):
        for item in node.items:
            call = item.context_expr
            is_query = isinstance(call, ast.Call) and dotted(call.func).endswith(".transaction")
            if is_query and isinstance(item.optional_vars, ast.Name):
                self.transactions.add(item.optional_vars.id)
        self.generic_visit(node)

    # Where the code runs

    def visit_function(self, node):
        before = self.function, self.in_loop
        self.function, self.in_loop = node, False
        self.generic_visit(node)
        self.function, self.in_loop = before

    visit_FunctionDef = visit_AsyncFunctionDef = visit_Lambda = visit_function

    def visit_loop(self, node):
        before = self.in_loop
        for name, value in ast.iter_fields(node):
            # "for row in db.all(...)" runs the query once
            self.in_loop = before or name not in ("iter", "target", "orelse")
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    self.visit(child)
        self.in_loop = before

    visit_For = visit_AsyncFor = visit_While = visit_loop

    def visit_list(self, node):
        before = self.in_loop
        self.visit(node.generators[0].iter)
        self.in_loop = True
        for generator in node.generators:
            for child in generator.ifs:
                self.visit(child)
        for generator in node.generators[1:]:
            self.visit(generator.iter)
        for name in ("elt", "key", "value"):
            if hasattr(node, name):
                self.visit(getattr(node, name))
        self.in_loop = before

    visit_ListComp = visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_list

    def visit_Await(self, node):
        self.awaited.add(node.value)
        self.generic_visit(node)

    # The slow calls

    def visit_Call(self, node):
        name = dotted(node.func)
        start, _, method = name.rpartition(".")
        on_database = start in self.databases and method in QUERIES
        in_transaction = start in self.transactions and method in QUERIES
        in_model = name in self.model_functions or start in self.models

        if isinstance(self.function, ast.AsyncFunctionDef) and node not in self.awaited:
            if on_database or in_model or name in WAITS:
                self.blocked(node, name)
        if name == "connect" and self.function:
            self.tip(node, "connect() in a function opens new connections every time. "
                           "Call it once, at the top of the file")
        if self.in_loop:
            if (on_database or in_transaction) and method in READS:
                self.tip(node, f"{name}() in a loop runs one query per item. "
                               "Get all rows with one query, using JOIN or IN")
            elif on_database and method in ("execute", "transaction"):
                self.tip(node, f"{name}() in a loop saves one by one. "
                               'Put "with db.transaction() as tx:" around the loop')
        if (on_database or in_transaction) and method in READS and node.args:
            self.check_sql(node, method)
        self.generic_visit(node)

    def blocked(self, node, name):
        instead = WAITS.get(name) or f'"def {self.function.name}", which runs in a thread'
        self.tip(node, f"{name}() in an async function stops all other requests until "
                       f"it is done. Use {instead}")

    def check_sql(self, node, method):
        sql = getattr(node.args[0], "value", None)
        if not isinstance(sql, str):
            return
        if re.search(r"\bselect\s+\*", sql, re.IGNORECASE):
            self.tip(node, "SELECT * reads every column. Name only the columns you need")
        plain = not re.search(r"\b(where|limit|top|fetch|group|count|sum|avg|min|max)\b", sql, re.I)
        if method == "all" and plain and re.match(r"\s*select\b", sql, re.IGNORECASE):
            self.tip(node, "This reads the whole table. Add LIMIT, and get the rest page by page")


def find_tips(text):
    """Return [(line, tip)] for Python code."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []  # Python itself shows this error when the app starts
    finder = Finder()
    finder.visit(tree)
    lines = text.splitlines()
    return sorted(tip for tip in set(finder.tips) if HIDE not in lines[tip[0] - 1])


def show_tips(files):
    """Print the tips for these files and return how many there are."""
    count = 0
    for file in sorted(files):
        if not file.endswith(".py"):
            continue
        try:
            text = Path(file).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        for line, tip in find_tips(text):
            count += 1
            print(f"Tip: {file}:{line}  {tip}", flush=True)
    return count
