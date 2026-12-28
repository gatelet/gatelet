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
    ".env.example": '''\
# Every setting Gatelet reads. Copy what you need into .env and fill it in.
# Never put real passwords or keys in this file: it goes into Git, and .env does not.
# A line that starts with # is off. Its value shows the default or an example.

# Needed for login (login=True and make_token). At least 32 characters.
# "gatelet new" and "gatelet run" make one in .env for you. On a server, make one with:
#   python -c "import secrets; print(secrets.token_hex(32))"
SECRET_KEY=

# The built-in server
HOST=127.0.0.1
PORT=8000
THREADS=20

# Names your app answers to, needed for your own domain
# ALLOWED_HOSTS=shop.example.com,www.shop.example.com

# Database: one URL, or the DB_ settings below. Without them, "gatelet add" uses app.db (SQLite).
# DATABASE_URL=postgresql://user:password@localhost:5432/mydb
# DB_TYPE is sqlite, postgresql, mysql, mssql, mongodb or redis
# DB_TYPE=postgresql
# DB_HOST=localhost
# DB_PORT=5432
# DB_NAME=mydb
# DB_USER=
# DB_PASSWORD=
# DB_OPTIONS=sslmode=require

# AI: used by "gatelet add ai". Keys cost money when used, so keep them only in .env.
# AI_PROVIDER is claude, openai or deepseek. A level in prompt.py can choose another one.
# AI_PROVIDER=claude
# AI_ENGINE is gatelet (calls the provider directly), langchain or langgraph
# AI_ENGINE=gatelet
# ANTHROPIC_API_KEY=
# OPENAI_API_KEY=
# DEEPSEEK_API_KEY=
# CLAUDE_MODEL=claude-opus-5-6
# OPENAI_MODEL=gpt-6.2-sol
# DEEPSEEK_MODEL=deepseek-flash
# AI_MAX_TOKENS=16000
# AI_TIMEOUT=300

# Mail: used by "gatelet add mail". MAIL_PROVIDER is gmail, outlook, yahoo, icloud, zoho, aol,
# gmx, yandex, fastmail or imap (any other). resend also works.
# To send only: sendgrid, mailgun or brevo.
# MAIL_PROVIDER=gmail
# MAIL_ADDRESS=you@gmail.com
# Most mail apps need an app password here. Gmail: https://myaccount.google.com/apppasswords
# MAIL_PASSWORD=
# Only if you sign in with something other than your address
# MAIL_USER=
# Outlook: your app's client ID, then run "gatelet mail" to sign in
# OUTLOOK_CLIENT_ID=
# OUTLOOK_TENANT=common
# RESEND_API_KEY=
# Any other mail app: MAIL_PROVIDER=imap, with its address, password and servers
# MAIL_IMAP_HOST=imap.example.com
# MAIL_IMAP_PORT=993
# MAIL_SMTP_HOST=smtp.example.com
# MAIL_SMTP_PORT=465

# Logs: one file per day in LOG_DIR. LOG_KEEP_DAYS=0 keeps all files.
LOG_ENABLED=false
# LOG_DIR=logs
# LOG_LEVEL=INFO
# LOG_KEEP_DAYS=0

# Cloud secrets: env (none), aws or azure
# SECRETS_SOURCE=env
# AWS_SECRET_NAME=my-app/prod
# AWS_REGION=ap-south-1
# AZURE_VAULT_URL=https://my-vault.vault.azure.net
# AZURE_SECRET_NAMES=DB-USER,DB-PASSWORD
''',
    ".gitignore": '''\
.env
.outlook-token
.venv/
__pycache__/
*.db
*.db-shm
*.db-wal
logs/
''',
    "requirements.txt": "gatelet\n",
}
