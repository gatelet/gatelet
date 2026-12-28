## Install

You need Python 3.9 or newer.

```bash
pip install gatelet
```

The core installs no other packages. Add a driver only when you need it, for example `pip install "gatelet[postgres]"`. The names are `postgres`, `mysql`, `mssql`, `mongodb`, `redis`, `aws`, `azure`, `claude`, `openai`, `deepseek`, `langchain`, `langgraph`, `server` and `all`.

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
.env               your settings, kept out of Git
.env.example       a list of every setting
```

- To use the current folder, run `gatelet new .`. Files that exist are never replaced.
- To change the address, use `gatelet run --port 9000`, or set `PORT` in `.env`.
- If the port is in use, Gatelet takes the next free one, such as 8001. The terminal shows the address to open.
- The app restarts when a `.py`, `.html` or `.env` file changes. Use `gatelet run --no-reload` to stop that.
- If the `gatelet` command is not found, use `python -m gatelet` in its place.

## Add a controller, model and view

Run one command in your project folder:

```bash
gatelet add product
```

It creates these files, and connects them in `app/routes.py`:

```text
app/models/product.py                    reads and saves the data
app/views/product.html                   the page
app/controllers/product_controller.py    connects the two
app/database.py                          only if you have none yet
```

If the app is running, it restarts by itself. Then open:

- `/products` for a page with a form to add one
- `/docs` to try the `GET` and `POST` APIs at `/api/products`

The data is saved in an SQLite file named `app.db`, or in the database you set in `.env`. The new model has only a `name`, so add your own columns to the three files. If you change a table that already exists, change it in the database too. Files that exist are never replaced.

The API returns the newest 50. Use `/api/products?page_number=2` for the next 50.

## Speed tips

While `gatelet run` is on, it reads your code each time you save and shows what will be slow, and what to do instead:

```text
Tip: app/models/order.py:12  db.one() in a loop runs one query per item. Get all rows with one query, using JOIN or IN
```

It finds:

- Slow calls in an `async def` function, such as a database query. They stop all other requests. Use a normal `def`.
- Queries inside a loop
- Saving rows one by one without a transaction
- `SELECT *`, and queries that read a whole table
- `connect()` inside a function

It also shows a tip when a request runs 10 or more queries, or takes longer than half a second.

Run `gatelet check` to see all tips from your code. To hide a tip, put `# tip: ok` at the end of its line. The tips are only hints from reading your code, so they can miss things.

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
- `app.post()` also reads values from a JSON object or an HTML form in the body. Each value must be a `str`, `int`, `float` or `bool`; lists and nested objects are not supported yet.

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

A browser page on a different address is refused. The built-in server accepts messages up to 1 MB. `login=True` does not work here yet, so check the visitor yourself before you expose a socket.

## HTML pages

```python
from gatelet import render


@app.get("/page/{name}")
def page(name: str):
    return render("page.html", name=name)
```

In `page.html`, write `$name` where the value goes. Write `$$` for a dollar sign.

Gatelet protects these pages from XSS, where a visitor types code to attack other visitors:

- Typed HTML is shown as text and does not run.
- A link value such as `javascript:...` becomes `#`.
- Values are refused with an error inside `<script>`, `<style>`, comments, `onclick` and `style`, and in attributes without quotes.
- Only `<script>` tags written in your template can run. `onclick="..."` does not run, so use `addEventListener` in a script.

To use a value in a script, put it in a `data-` attribute first:

```html
<div id="user" data-name="$name"></div>
<script>
  const name = document.getElementById("user").dataset.name;
</script>
```
 Templates have no loops or conditions yet.

## Login

Save a password hash, never the password. Then give the user a signed token when they log in:

```python
from gatelet import App, check_password, hash_password, make_token
from gatelet.db import connect

app = App()
db = connect("sqlite:///app.db")
db.execute("CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, password TEXT)")


@app.post("/signup")
def signup(name: str, password: str):
    if db.one("SELECT name FROM users WHERE name = ?", [name]):
        return {"error": "This name is taken"}
    db.execute("INSERT INTO users VALUES (?, ?)", [name, hash_password(password)])
    return {"added": name}


@app.post("/login")
def login(name: str, password: str):
    row = db.one("SELECT password FROM users WHERE name = ?", [name])
    if not check_password(password, row and row["password"]):
        return {"error": "Wrong name or password"}
    return {"token": make_token(name, minutes=60)}


@app.get("/me", login=True)
def me(user: str):
    return {"user": user}
```

- `login=True` refuses anyone without a valid token, with status 401. The `user` parameter comes from the token, never from the URL.
- Send the token in a header: `Authorization: Bearer <token>`. In Swagger, click **Authorize** and paste it.
- Tokens need `SECRET_KEY` in `.env`. `gatelet new` makes one for you, and `gatelet run` adds one if it is missing. On a server, make one with `python -c "import secrets; print(secrets.token_hex(32))"` and set it yourself.
- Send passwords in the body, not in the URL, and use HTTPS outside your own computer.
- A token works until it expires. Changing `SECRET_KEY` logs everyone out.
- WebSockets have no `login=True` yet, and Gatelet does not limit how often someone can guess a password.

| Job | Algorithm |
|---|---|
| Passwords | scrypt with a random salt for each password |
| Tokens | JWT signed with HMAC-SHA256 (HS256) |

Both come with Python. Do not write your own algorithm, because small mistakes make it easy to break.

## Databases

```python
from gatelet.db import connect

db = connect("sqlite:///app.db")

db.execute("CREATE TABLE IF NOT EXISTS products (id INTEGER PRIMARY KEY, name TEXT)")
db.execute("INSERT INTO products (name) VALUES (?)", ["Pen"])
db.all("SELECT id, name FROM products ORDER BY id LIMIT 50")
db.one("SELECT id, name FROM products WHERE id = ?", [1])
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

SQLite keeps new changes in `app.db-wal` for a while. Stop the app before you copy `app.db`, or copy `app.db`, `app.db-wal` and `app.db-shm` together.

To save several changes together, or none of them. This is also much faster than saving them one by one:

```python
with db.transaction() as tx:
    tx.execute("UPDATE accounts SET amount = amount - ? WHERE id = ?", [100, 1])
    tx.execute("UPDATE accounts SET amount = amount + ? WHERE id = ?", [100, 2])
```

Inside `async def`, use `await asyncio.to_thread(db.all, sql)`. For MongoDB and Redis, `connect()` returns that driver's own client. SQL Server also needs Microsoft's ODBC Driver 18.

To take the connection from your settings instead, use `connect(url_from_env("sqlite:///app.db"))`, with `url_from_env` from `gatelet.db`.

## AI orchestration

An orchestration answers in levels. For example, the first level works out what the person wants, the second answers, and the third checks the answer. You write the levels in `prompt.py`, and Gatelet runs them.

```bash
gatelet add ai
pip install "gatelet[claude]"
```

This creates `prompt.py` in your project folder and an API in `app/controllers/ai_controller.py`, and adds the settings to `.env`. Put your key there:

```ini
AI_PROVIDER=claude
ANTHROPIC_API_KEY=your-key
```

Run `gatelet run`, open `/docs` and try `POST /ai/{name}` with `assistant` as the name.

### Your prompts

Each dict in `prompt.py` is one orchestration, and each entry in it is a level:

```python
support = {
    "understand": "Say in one sentence what the customer needs.",
    "answer": "Write a friendly answer.",
    "check": {
        "prompt": "Correct any mistakes. Reply only with the final answer.",
        "provider": "openai",
    },
}
```

- To add a level, add an entry. To add an orchestration, add a dict. `support` above is at once available at `/ai/support`.
- Levels run from top to bottom. Each one reads the visitor's text and the answers of the levels above it. The last answer is the result.
- A level is a prompt, or a dict with `prompt` and, if you want, `provider` and `model`.
- A dict whose name starts with `_` is not an orchestration.
- `GET /ai` lists your orchestrations and their levels.

To use one in your own code:

```python
from gatelet import ai

reply = ai.run("support", "My order is late")
reply["answer"]                  # the last answer
reply["levels"]["understand"]    # the answer of one level
```

`ai.run()` raises `ai.AIError` when something in `.env` or `prompt.py` is wrong, or when a provider does not answer. Call it from a normal `def`. In `async def`, use `await asyncio.to_thread(ai.run, name, text)`.

### Providers

| `AI_PROVIDER` | Key | Model, unless you set another | Install |
|---|---|---|---|
| `claude` | `ANTHROPIC_API_KEY` | `claude-opus-5-6`, or `CLAUDE_MODEL` | `gatelet[claude]` |
| `openai` | `OPENAI_API_KEY` | `gpt-6.2-sol`, or `OPENAI_MODEL` | `gatelet[openai]` |
| `deepseek` | `DEEPSEEK_API_KEY` | `deepseek-flash`, or `DEEPSEEK_MODEL` | `gatelet[deepseek]` |

You can use several in one app: put each key in `.env`, and choose the provider in each level. Model names change, so check your provider's list.

Any other service with an OpenAI-style API works too. Choose a name and set its address and model. This one runs on your own computer with Ollama:

```ini
AI_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434/v1
OLLAMA_MODEL=your-model
```

Add `OLLAMA_API_KEY` if the service needs a key. Install `gatelet[openai]` for these.

### LangChain and LangGraph

`AI_ENGINE` chooses what runs the levels. Your prompts stay the same.

| `AI_ENGINE` | What it does | Install |
|---|---|---|
| `gatelet` (default) | Calls the provider's own package | see above |
| `langchain` | Calls the provider through LangChain | `gatelet[langchain]` |
| `langgraph` | Makes a LangGraph graph with one node for each level, and calls through LangChain | `gatelet[langgraph]` |

### Good to know

- **Each level is one paid call.** Before other people can open your app, use `app.post("/ai/{name}", login=True)` in `app/routes.py`. Otherwise anyone can spend your credit.
- The visitor's text is sent to the provider you choose. It is kept apart from your prompts, but a visitor can still try to talk the AI out of them, so do not put secrets in a prompt or trust an answer without a check.
- `AI_MAX_TOKENS` limits the length of each answer, and `AI_TIMEOUT` is the longest wait in seconds.
- Claude can decline a request for safety. With the `gatelet` engine, Claude then lets another Claude model try. `claude-opus-5-6` also needs an account that allows Anthropic to keep data for 30 days; otherwise set `CLAUDE_MODEL=claude-opus-5-5`.
- Not built in yet: streaming, chat history, tools, and levels that run at the same time.

## Mail

Your app can read and send mail with Gmail, Outlook, Yahoo, iCloud, Zoho, Resend and any other mail app that has IMAP and SMTP, which most do. No extra package is needed.

```bash
gatelet add mail
```

This adds the settings to `.env`, and an API at `/mail`. Fill in the settings for your account, as shown below. Then try them:

```bash
gatelet mail                      # shows your 5 newest messages
gatelet mail --to you@example.com # sends a test message
```

### In your code

```python
from gatelet import mail

for message in mail.read(count=10, unread=True):
    print(message["from"], message["subject"], message["text"])

mail.send("asha@example.com", "Your order", "It is on its way.")
```

- `mail.read()` returns the newest messages first, at most 50. Each has `id`, `from`, `to`, `subject`, `date`, `text` and `has_attachments`. Reading does not mark them as read.
- `mail.send()` also takes a list of up to 50 addresses, `html="..."` and `reply_to="..."`. Everyone in the list can see the other addresses.
- Both raise `mail.MailError` when a setting is wrong or the service refuses. In `async def`, use `await asyncio.to_thread(mail.read)`.

### Gmail

```ini
MAIL_PROVIDER=gmail
MAIL_ADDRESS=you@gmail.com
MAIL_PASSWORD=your-app-password
```

Your normal password does not work. Turn on 2-Step Verification, then make an app password at <https://myaccount.google.com/apppasswords>. Google does not offer app passwords for most work and school accounts.

### Outlook

Microsoft has no password sign-in for apps, so you register your app once:

1. Open **App registrations** at <https://entra.microsoft.com> and choose **New registration**. Allow personal Microsoft accounts as well.
2. Copy the **Application (client) ID** into `.env`.
3. Under **Authentication**, set **Allow public client flows** to **Yes**.

```ini
MAIL_PROVIDER=outlook
OUTLOOK_CLIENT_ID=your-client-id
```

Run `gatelet mail`. It shows an address and a code. Open the address, enter the code and allow access. Gatelet keeps the sign-in in a file named `.outlook-token`, which gives access to the mailbox, so never share it or put it in Git. Your server needs its own sign-in. If the sign-in ends, run `gatelet mail --login`. Some companies must approve the app first, or need their own `OUTLOOK_TENANT`.

### Resend

```ini
MAIL_PROVIDER=resend
MAIL_ADDRESS=hello@your-domain.com
RESEND_API_KEY=your-key
```

`MAIL_ADDRESS` must be on a domain you verified at Resend. To read mail, turn on receiving for the domain there. Resend does not keep track of unread mail, so `unread=True` gives an error.

### Yahoo, iCloud, Zoho and others

For these, you need only three settings:

```ini
MAIL_PROVIDER=yahoo
MAIL_ADDRESS=you@yahoo.com
MAIL_PASSWORD=your-app-password
```

| `MAIL_PROVIDER` | Reads | Sends | `MAIL_PASSWORD` |
|---|---|---|---|
| `yahoo`, `icloud`, `aol`, `fastmail` | yes | yes | An app password from your account's security page |
| `zoho`, `yandex` | yes | yes | An app password. Turn on IMAP in the mail settings first |
| `gmx` | yes | yes | Your password. Turn on IMAP in the mail settings first |
| `sendgrid` | no | yes | Your API key |
| `mailgun`, `brevo` | no | yes | The SMTP password or key, with its user name in `MAIL_USER` |

Some mail apps use other servers in some countries or for your own domain. Then add the servers they show you. For a Zoho account in India, for example:

```ini
MAIL_IMAP_HOST=imap.zoho.in
MAIL_SMTP_HOST=smtp.zoho.in
```

### Any other mail app

```ini
MAIL_PROVIDER=imap
MAIL_ADDRESS=you@example.com
MAIL_PASSWORD=your-password
MAIL_IMAP_HOST=imap.example.com
MAIL_SMTP_HOST=smtp.example.com
```

Search your mail app's help for "IMAP and SMTP settings" to find the server names. This also covers a company's own mail server and mail from a web host. If sending uses port 587, set `MAIL_SMTP_PORT=587`. If you sign in with a user name that is not your address, set `MAIL_USER`. To send only, leave out `MAIL_IMAP_HOST`. The connection is always encrypted.

A mail app without IMAP cannot be used. Proton Mail is one example: it needs a paid extra program on your computer, which does not work with Gatelet.

### The /mail API

`GET /mail` reads and `POST /mail` sends. Both need a login, because without one anyone who opens the app could read your mail and send as you. To try them in `/docs`, make a token in your project folder, then click **Authorize** and paste it:

```bash
python -c "from gatelet import make_token; print(make_token('me'))"
```

Every user who can log in shares this one mailbox. If your app has sign-ups, check the user in `mail_controller.py`.

### Let AI answer mail

Together with an orchestration named `support` in `prompt.py`:

```python
from gatelet import ai, mail

for message in mail.read(count=5, unread=True):
    draft = ai.run("support", message["text"] or message["subject"])["answer"]
    print(message["from"], draft)
```

Read each draft before you send it. Anyone can write to you, also to trick the AI.

Not built in yet: opening or sending attachments, other folders, and marking or deleting mail.

## Settings

Gatelet reads a `.env` file from the folder you run it in. Read any value with `os.getenv("NAME")`. System variables win over cloud secrets, and cloud secrets win over `.env`.

| Setting | Default | What it does |
|---|---|---|
| `HOST` | `127.0.0.1` | Address of the built-in server |
| `PORT` | `8000` | Port of the built-in server |
| `ALLOWED_HOSTS` | local names | Names the app answers to, such as `shop.example.com` |
| `SECRET_KEY` | none | Signs login tokens; 32 characters or more |
| `THREADS` | `20` | Threads for normal functions |
| `DATABASE_URL` | none | Whole database URL; replaces all `DB_` values |
| `DB_TYPE` | none | `sqlite`, `postgresql`, `mysql`, `mssql`, `mongodb` or `redis` |
| `DB_HOST`, `DB_PORT` | `localhost`, the usual port | Where the database is |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | none | Database name and login |
| `DB_OPTIONS` | none | Added to the URL, such as `sslmode=require` |
| `AI_PROVIDER` | `claude` | Who answers: `claude`, `openai`, `deepseek` or your own name |
| `AI_ENGINE` | `gatelet` | `gatelet`, `langchain` or `langgraph` |
| `AI_MAX_TOKENS` | `16000` | Longest answer of one level |
| `AI_TIMEOUT` | `300` | Seconds to wait for one level |

The keys and models of the AI providers are in the AI orchestration section, and the mail settings are in the Mail section. The database settings are used when you call `url_from_env()`.

`.env.example` lists every setting. Put it in Git so other people know what to fill in, but never put real passwords in it. Keep `.env` itself out of Git. For a project made before 0.6.1, run `gatelet env` to create the example file.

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
- Values in HTML pages cannot run as code, and values passed with `?` cannot change your SQL.

You need to do these:

- Add `login=True` to every API that is not for everyone. Without it, anyone who can open the app can use that API.
- Keep `SECRET_KEY` private. Anyone who has it can log in as any user.
- If you set `HOST=0.0.0.0`, everyone on your network can open the app. Set `ALLOWED_HOSTS` as well.
- Never use a value from the URL directly as a file name. It can contain `..` and reach other folders.

## Run it on a server

The built-in server is for development. Gatelet follows the ASGI standard, so an ASGI server can run it:

```bash
pip install "gatelet[server]"
uvicorn main:app --host 127.0.0.1 --port 8000
```

To use more of the server's processor, add `--workers 4`. Each worker is a separate copy of the app, with its own memory and database connections. Set `LOG_LEVEL=WARNING` to stop writing a log line for every request.

Uvicorn keeps its own access log, which includes query strings. Turn it off with `--no-access-log`.

Gatelet has no CORS or request limits yet. Do not put it on the public internet without a proxy in front that handles HTTPS and access.

## Problems and fixes

- **There is no `main.py`**: `pip install` adds only the framework. Run `gatelet new myapp` to create a project.
- **`ModuleNotFoundError: gatelet`**: activate the virtual environment where you installed it.
- **`Run: pip install ...`**: the database or cloud driver is missing. Run the command shown.
- **A change in `.env` has no effect**: check that the same name is not set as a system variable.
- **403 Unknown host**: add the name you use in the browser to `ALLOWED_HOSTS` in `.env`.
- **403 Refused: sent by another website**: the page that sent the request has a different address or port. Serve it from the same address, or send the request through your page's own server.
- **Login needs SECRET_KEY**: `gatelet run` adds it to `.env` for you from version 0.6.1. On a server, or if yours is shorter than 32 characters, set it as shown in the Login section.
- **A script on a page does not run**: move code out of `onclick="..."` and into a `<script>` in the template.
- **405 Method not allowed**: the path exists, but for the other method.
- **The app is not on port 8000**: another program uses it, often an earlier `gatelet run`. Open the address in the terminal, or stop the other program.
- **A new `HOST` or `PORT` in `.env` has no effect**: stop the app with Ctrl+C and run it again.
