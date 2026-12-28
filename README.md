# Gatelet

Gatelet is a small Python web framework with no dependencies. It checks the type of every URL value before your function runs, and includes Swagger API docs, login, WebSockets and SQLite. The core needs only Python 3.9 or newer.

[Website](https://gatelet.github.io/) · [Guide](https://gatelet.github.io/docs.html) · [Compared with Flask, FastAPI and Bottle](https://gatelet.github.io/compare.html)

> **Early version (0.8.x).** Good for learning, prototypes and internal tools. It has no middleware or request limits yet, so it is not ready for a public production site.

## Install

```bash
pip install gatelet
```

If you have an older version, run `pip install --upgrade gatelet`. The `gatelet` command needs 0.2.0 or newer.

## Start a project

```bash
gatelet new myapp
cd myapp
gatelet run
```

Open <http://127.0.0.1:8000>. Add your URLs in `app/routes.py`. The app restarts by itself when you save, and <http://127.0.0.1:8000/docs> lists every API so you can try it. Run `gatelet add product` to create a model, a view and a controller together. To use the current folder instead, run `gatelet new .`.

## Or use one file

Save this as `main.py`:

```python
from gatelet import App

app = App()


@app.get("/hello/{name}")
def hello(name: str, times: int = 1):
    return {"message": f"Hello {name}! " * min(times, 100)}


if __name__ == "__main__":
    app.run()
```

Run `gatelet run`, then open <http://127.0.0.1:8000/hello/World?times=2>.

Try `?times=abc` too. Gatelet replies with status 422 and `{"errors": {"times": "must be int"}}`, and your function is never called.

## What it does

- `gatelet new` creates a project and `gatelet run` starts it
- Routes with typed values from the URL
- Swagger API docs at `/docs`, made from your routes
- Automatic restart when your code changes
- Speed tips in the terminal while you write code
- `async def` functions on the event loop, and normal `def` functions in threads
- WebSockets
- JSON and form values in POST requests
- Login with scrypt password hashes and signed JWT tokens
- HTML pages protected from XSS
- One `connect()` for SQLite, PostgreSQL, MySQL, SQL Server, MongoDB and Redis
- Settings from `.env`, AWS Secrets Manager or Azure Key Vault
- AI orchestration: levels of prompts in `prompt.py`, answered by Claude, OpenAI or DeepSeek, also through LangChain or LangGraph ([how to](https://gatelet.github.io/ai.html))
- Read and send mail with Gmail, Outlook, Yahoo, iCloud, Zoho, Resend or any IMAP mailbox ([how to](https://gatelet.github.io/mail.html))
- One log file per day, switched on from `.env`

## Optional packages

Install only what you use:

```bash
pip install "gatelet[postgres]"
pip install "gatelet[mysql,redis,aws]"
pip install "gatelet[all]"
```

Available: `postgres`, `mysql`, `mssql`, `mongodb`, `redis`, `aws`, `azure`, `claude`, `openai`, `deepseek`, `langchain`, `langgraph`, `server`, `all`.

## Not built in yet

Nested JSON, file uploads, middleware, CORS, static files, and custom status codes and headers.

## What has been tested

The test suite covers routing, the built-in server, WebSockets, views, settings, logs and SQLite. PostgreSQL, MariaDB and Redis were checked by hand. SQL Server, MongoDB and real AWS or Azure accounts have not been tested. The AI providers were tested with a local stand-in server, not with real accounts. The same is true for the mail services.

## Learn more

Read the [full guide](https://gatelet.github.io/docs.html). To work on Gatelet itself, read [CONTRIBUTING.md](https://github.com/gatelet/gatelet/blob/main/CONTRIBUTING.md).

## Licence

MIT
