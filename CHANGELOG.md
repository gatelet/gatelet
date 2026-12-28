# Changelog

## 0.8.0

- Mail. `mail.read()` gets the newest mail and `mail.send()` sends one, with
  Gmail, Outlook, Yahoo, iCloud, Zoho, Resend or any mailbox with IMAP and SMTP.
  SendGrid, Mailgun and Brevo can send. It needs no extra packages.
- `gatelet add mail` creates an API for signed-in users, and `gatelet mail`
  tries your settings.

## 0.7.0

- AI orchestration. `gatelet add ai` creates `prompt.py`, where you write levels
  of prompts, and an API at `/ai/{name}`. A new level or a new orchestration in
  that file works without other changes.
- Choose Claude, OpenAI, DeepSeek or another service with an OpenAI-style API in
  `.env`, or for each level. `AI_ENGINE` runs the levels directly, with LangChain
  or with LangGraph. All of these are optional packages.

## 0.6.1

- `gatelet run` adds a new `SECRET_KEY` to `.env` when your app uses login and
  has none, so older projects can use login without extra steps. On a server you
  still set it yourself.
- New projects get `.env.example`, a list of every setting that is safe to put
  in Git. In an older project, run `gatelet env` to create it.
- `.env`: a value that is only a comment, such as `NAME= # note`, is empty.

## 0.6.0

Faster, and it helps you write fast code.

- `gatelet run` shows speed tips in the terminal when your code will be slow,
  such as a query in a loop. `gatelet check` shows them all. Hide one with
  `# tip: ok` on its line.
- The built-in server keeps connections open, so a page with many requests
  loads faster. It refuses requests with an unclear length, and answers `HEAD`
  without a body.
- HTML pages are checked and split once, then kept in memory until the file
  changes.
- SQLite: many readers no longer slow each other down, and saving uses WAL
  mode. Next to `app.db` you can see `app.db-wal` and `app.db-shm`. Stop the
  app before you copy the database, or copy all three.
- `db.one()` reads one row instead of all.
- Commands start faster, and `gatelet run` uses less memory.
- `gatelet add` creates a list that reads 50 rows at a time.

## 0.5.0

- `gatelet add product` creates a model, a view and a controller, and connects
  them in `app/routes.py`. Files that exist are never replaced.

## 0.4.0

- XSS: values in HTML pages can no longer run as code. Links such as
  `javascript:...` become `#`, and `render()` refuses values inside scripts,
  styles, comments and attributes without quotes.
- XSS: pages send a Content-Security-Policy, so only `<script>` tags from your
  own template run. Attributes such as `onclick="..."` no longer run. Use
  `addEventListener`, or `App(csp=False)`.
- Passwords: `hash_password()` and `check_password()`, with scrypt.
- Login: `make_token()`, and `login=True` on a route. Tokens are JWTs signed
  with HMAC-SHA256. They need `SECRET_KEY` in `.env`; new projects get one.
- POST functions read JSON objects and HTML forms, and Swagger shows them.

## 0.3.3

Security fixes. Please upgrade.

- An app on your own computer answers only to local names, so a website cannot
  read it by pointing its own name at your computer. Add other names, such as a
  tunnel's, to `ALLOWED_HOSTS`.
- POST requests sent by pages on other websites are refused.
- Many tiny WebSocket pieces can no longer keep the server busy.
- A request can no longer write fake lines in the log.
- `float` values refuse `nan` and `inf`.
- Replies tell browsers not to guess the content type, and not to show the app
  inside another website.

## 0.3.2

- If the port is in use, the app starts on the next free one and shows it.

## 0.3.1

- Swagger UI at `/docs`, made from your routes. The OpenAPI file is at
  `/openapi.json`. Turn both off with `App(docs=False)`.
- `gatelet run` restarts the app when your code, HTML or `.env` changes.
  Turn it off with `--no-reload`.

## 0.2.0

- `gatelet new myapp` creates a ready-to-run project.
- `gatelet run` starts the project in the current folder.

## 0.1.0

First version: typed routes, async and threaded functions, WebSockets, HTML
views, database connections, `.env` and cloud secrets, and daily log files.
