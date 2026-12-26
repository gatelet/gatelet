## Install

You need Python 3.9 or newer.

```bash
pip install gatelet
```

The core installs no other packages. Add a driver only when you need it, for example `pip install "gatelet[postgres]"`. The names are `postgres`, `mysql`, `mssql`, `mongodb`, `redis`, `aws`, `azure`, `server` and `all`.

## Start a project

```bash
gatelet new myapp
cd myapp
gatelet run
```

Open `http://127.0.0.1:8000`. You get these files:

```text
main.py            starts the app
app/routes.py      every URL
app/models/        data and rules
app/views/         HTML pages
app/controllers/   connects the two
.env               settings
```

- To use the current folder, run `gatelet new .`. Files that exist are never replaced.
- To change the address, use `gatelet run --port 9000`, or set `PORT` in `.env`.
- If the port is in use, Gatelet takes the next free one, such as 8001. The terminal shows the address to open.
- The app restarts when a `.py`, `.html` or `.env` file changes. Use `gatelet run --no-reload` to stop that.
- If the `gatelet` command is not found, use `python -m gatelet` in its place.

## Or use one file

Save this as `main.py`, then run `gatelet run`.

```python
from gatelet import App

app = App()


@app.get("/hello/{name}")
def hello(name: str, times: int = 1):
    return {"message": f"Hello {name}! " * min(times, 100)}


if __name__ == "__main__":
    app.run()
```

Open `http://127.0.0.1:8000/hello/World?times=2`. `gatelet run` restarts the app when you save a change. If you use `python main.py`, restart it yourself.

## Routes and values

Names in `{braces}` come from the path. Other parameters come from the query string, the part after `?`.

- Types can be `str`, `int`, `float` or `bool`. A parameter with no type is a `str`.
- A parameter with a default value is optional.
- A missing or wrong value gets a 422 reply that names the problem.
- Routes are checked in the order you add them, and the first match is used.
- `app.post()` works the same way, but it cannot read a request body yet.

Return a dict, list, string or number and Gatelet sends it as JSON.

## API docs (Swagger)

Open `http://127.0.0.1:8000/docs` to see every API and try it in the browser. There is nothing to set up. When you add a route and save, refresh the page and it is there.

```python
app = App(title="Shop API", version="2.0")


@app.get("/products/{id}")
def get_product(id: int, currency: str = "INR"):
    """Return one product."""
    return {"id": id, "currency": currency}
```

- The function name becomes the title, and the text in `"""quotes"""` becomes the description.
- Types and default values are read from the function.
- APIs are grouped by file, so `product_controller.py` becomes **product**.
- WebSockets are not shown, because Swagger cannot describe them.
- The OpenAPI file is at `/openapi.json`, for tools such as Postman.

The page loads Swagger UI from the internet, so it needs a connection. Anyone who can open your app can open `/docs`. To turn both addresses off, use `App(docs=False)`.

## Async and threads

```python
@app.get("/async")
async def with_async():
    await asyncio.sleep(1)
    return {"ok": True}


@app.get("/thread")
def with_thread():
    time.sleep(1)
    return {"ok": True}
```

Use `async def` when your libraries support `await`. Use a normal `def` for blocking code, which runs in a thread. Never call blocking code such as `time.sleep` inside `async def`, because every other request then waits.

The built-in server uses 20 threads. Change that with `THREADS` in `.env`, or `app.run(threads=50)`. Protect data that several threads change with `threading.Lock`.

## WebSockets

```python
@app.websocket("/ws/{name}")
async def echo(ws, name: str):
    async for message in ws:
        await ws.send(f"{name} said: {message}")
```

The function must be `async def`, with `ws` first. The loop ends when the visitor leaves. You can also call `await ws.receive()`, which returns `None` once the socket is closed, and `await ws.close()`.

A browser page on a different address is refused. The built-in server accepts messages up to 1 MB. There is no login check, so add your own before you expose a socket.

## HTML pages

```python
from gatelet import render


@app.get("/page/{name}")
def page(name: str):
    return render("page.html", name=name)
```

In `page.html`, write `$name` where the value goes. Values are escaped, so typed HTML is shown as text and does not run. Do not place values inside `<script>` tags. Write `$$` for a dollar sign. Templates have no loops or conditions yet.

## Databases

```python
from gatelet.db import connect

db = connect("sqlite:///app.db")

db.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT)")
db.execute("INSERT INTO products (name) VALUES (?)", ["Pen"])
db.all("SELECT * FROM products")
db.one("SELECT * FROM products WHERE id = ?", [1])
```

| Database | URL | Extra to install |
|---|---|---|
| SQLite | `sqlite:///app.db` | none |
| PostgreSQL | `postgresql://user:pass@host/db` | `postgres` |
| MySQL, MariaDB | `mysql://user:pass@host/db` | `mysql` |
| SQL Server | `mssql://user:pass@host/db` | `mssql` |
| MongoDB | `mongodb://host/db` | `mongodb` |
| Redis | `redis://host:6379/0` | `redis` |

**Always pass values with `?`.** Never build SQL from f-strings, because that lets visitors run their own SQL.

To save several changes together, or none of them:

```python
with db.transaction() as tx:
    tx.execute("UPDATE accounts SET amount = amount - ? WHERE id = ?", [100, 1])
    tx.execute("UPDATE accounts SET amount = amount + ? WHERE id = ?", [100, 2])
```

Inside `async def`, use `await asyncio.to_thread(db.all, sql)`. For MongoDB and Redis, `connect()` returns that driver's own client. SQL Server also needs Microsoft's ODBC Driver 18.

To take the connection from your settings instead, use `connect(url_from_env("sqlite:///app.db"))`, with `url_from_env` from `gatelet.db`.

## Settings

Gatelet reads a `.env` file from the folder you run it in. Read any value with `os.getenv("NAME")`. System variables win over cloud secrets, and cloud secrets win over `.env`.

| Setting | Default | What it does |
|---|---|---|
| `HOST` | `127.0.0.1` | Address of the built-in server |
| `PORT` | `8000` | Port of the built-in server |
| `ALLOWED_HOSTS` | local names | Names the app answers to, such as `shop.example.com` |
| `THREADS` | `20` | Threads for normal functions |
| `DATABASE_URL` | none | Whole database URL; replaces all `DB_` values |
| `DB_TYPE` | none | `sqlite`, `postgresql`, `mysql`, `mssql`, `mongodb` or `redis` |
| `DB_HOST`, `DB_PORT` | `localhost`, the usual port | Where the database is |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | none | Database name and login |
| `DB_OPTIONS` | none | Added to the URL, such as `sslmode=require` |

The database settings are used when you call `url_from_env()`. Keep `.env` out of Git.

## Cloud secrets

Set `SECRETS_SOURCE` to `env` (the default), `aws` or `azure`.

```ini
SECRETS_SOURCE=aws
AWS_SECRET_NAME=my-app/prod
AWS_REGION=ap-south-1
```

The AWS secret must be JSON, such as `{"DB_USER": "...", "DB_PASSWORD": "..."}`.

```ini
SECRETS_SOURCE=azure
AZURE_VAULT_URL=https://my-vault.vault.azure.net
AZURE_SECRET_NAMES=DB-USER,DB-PASSWORD
```

In Azure, `DB-USER` becomes `DB_USER` in your code. If `AZURE_SECRET_NAMES` is empty, every enabled secret is read.

Sign in with `aws configure` or `az login` on your computer, and use an IAM role or managed identity on a server. Secrets are read once at startup, and the app stops with an error if they cannot be read.

## Logs

| Setting | Default | What it does |
|---|---|---|
| `LOG_ENABLED` | `false` | Write a file for each day |
| `LOG_DIR` | `logs` | Folder for the files |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR` |
| `LOG_KEEP_DAYS` | `0` | Delete files older than this; `0` keeps all |

Messages always appear in the console. To write your own:

```python
import logging

log = logging.getLogger("gatelet.products")
log.info("Product added")
```

Query strings are not logged by the built-in server. Error details can still contain private values.

## Arrange a bigger app

`gatelet new` uses the MVC style: models hold data, views show it, and controllers connect the two. The Gatelet repository has a larger sample with a database and WebSockets.

Register functions from other files without the `@`:

```python
app.get("/products")(product_controller.index)
```

## Security

Gatelet does these for you:

- An app on `127.0.0.1` answers only to `localhost` and `127.0.0.1`. If you use a tunnel such as ngrok, add its name to `ALLOWED_HOSTS` in `.env`.
- POST requests and WebSockets from pages on other websites are refused. Programs such as `curl`, Postman and other servers still work.
- Other websites cannot show your app inside a frame.
- Values in HTML pages are escaped, and values passed with `?` cannot change your SQL.

You need to do these:

- Add your own login check. Gatelet has none, so anyone who can open the app can use every API.
- If you set `HOST=0.0.0.0`, everyone on your network can open the app. Set `ALLOWED_HOSTS` as well.
- Never use a value from the URL directly as a file name. It can contain `..` and reach other folders.
- Never put a value in a link's `href` unless you check that it starts with `https://` or `/`.

## Run it on a server

The built-in server is for development. Gatelet follows the ASGI standard, so an ASGI server can run it:

```bash
pip install "gatelet[server]"
uvicorn main:app --host 127.0.0.1 --port 8000
```

Uvicorn keeps its own access log, which includes query strings. Turn it off with `--no-access-log`.

Gatelet has no login, CORS or request limits yet. Do not put it on the public internet without a proxy in front that handles HTTPS and access.

## Problems and fixes

- **There is no `main.py`**: `pip install` adds only the framework. Run `gatelet new myapp` to create a project.
- **`ModuleNotFoundError: gatelet`**: activate the virtual environment where you installed it.
- **`Run: pip install ...`**: the database or cloud driver is missing. Run the command shown.
- **A change in `.env` has no effect**: check that the same name is not set as a system variable.
- **403 Unknown host**: add the name you use in the browser to `ALLOWED_HOSTS` in `.env`.
- **403 Refused: sent by another website**: the page that sent the request has a different address or port. Serve it from the same address, or send the request through your page's own server.
- **405 Method not allowed**: the path exists, but for the other method.
- **The app is not on port 8000**: another program uses it, often an earlier `gatelet run`. Open the address in the terminal, or stop the other program.
- **A new `HOST` or `PORT` in `.env` has no effect**: stop the app with Ctrl+C and run it again.
