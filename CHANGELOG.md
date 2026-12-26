# Changelog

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
