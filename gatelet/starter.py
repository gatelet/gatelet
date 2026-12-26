"""The files that "gatelet new" writes: file path -> content."""

FILES = {
    "main.py": '''\
from app.routes import register
from gatelet import App

app = App()
register(app)


if __name__ == "__main__":
    app.run()
''',
    "app/__init__.py": "",
    "app/routes.py": '''\
"""All URLs in one place."""
from app.controllers import home_controller


def register(app):
    app.get("/")(home_controller.index)
    app.get("/hello/{name}")(home_controller.hello)
''',
    "app/controllers/__init__.py": '''\
"""Controllers: receive a request, use a model, return a view or data."""
''',
    "app/controllers/home_controller.py": '''\
from app.models.greeting import make_greeting
from app.views import page


def index():
    """HTML response."""
    return page("home.html", message="Your Gatelet app is running")


def hello(name: str, times: int = 1):
    """JSON response."""
    return {"message": make_greeting(name, times)}
''',
    "app/models/__init__.py": '''\
"""Models: your data and business rules."""
''',
    "app/models/greeting.py": '''\
def make_greeting(name, times=1):
    return f"Hello {name}! " * min(times, 100)
''',
    "app/views/__init__.py": '''\
"""Views: the HTML pages in this folder."""
from pathlib import Path

from gatelet import render

FOLDER = Path(__file__).parent


def page(file, **values):
    return render(FOLDER / file, **values)
''',
    "app/views/home.html": '''\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Gatelet</title>
</head>
<body>
  <h1>$message</h1>
  <p>Add your URLs in <code>app/routes.py</code>.</p>
  <p><a href="/docs">See and try your APIs</a></p>
</body>
</html>
''',
    ".env": '''\
HOST=127.0.0.1
PORT=8000
THREADS=20

# Signs login tokens. Keep it private, and use a different one on each server.
SECRET_KEY=$new_key

# Daily log files: logs/YYYY-MM-DD.log
LOG_ENABLED=false
''',
    ".gitignore": '''\
.env
.venv/
__pycache__/
*.db
*.db-shm
*.db-wal
logs/
''',
    "requirements.txt": "gatelet\n",
}
