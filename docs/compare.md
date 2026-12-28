## Which one should you use?

- **Gatelet** if you want typed URL values, API docs, login and a project layout from one small package, for learning, a prototype or an internal tool.
- **FastAPI** if you are building a public API, or need nested JSON and detailed validation.
- **Flask** if you want a mature framework with many extensions.
- **Bottle** if you want a single file with no dependencies and do not need async or WebSockets.

Gatelet is an early version. For a public production site, choose one of the other three today.

## Side by side

| | Gatelet | Flask | FastAPI | Bottle |
|---|---|---|---|---|
| Packages installed | 1 | 7 | 11 | 1 |
| Size on disk | 0.13 MB | 2.2 MB | 10.0 MB | 0.4 MB |
| Wrong query value gets a 422 reply | Built in | You write it | Built in | You write it |
| Swagger page at `/docs` | Built in | Extension | Built in | No |
| WebSockets | Built in | Extension | Built in | Extension |
| Nested JSON | Not yet | Yes | Yes, validated | Yes |
| File uploads | Not yet | Yes | Yes, with `python-multipart` | Yes |
| Middleware or request hooks | Not yet | Yes | Yes | Yes |
| Ready for public production sites | Not yet | Yes | Yes | Yes |

Sizes were measured on 27 December 2026, and on 28 December for Gatelet, with Python 3.13 on Linux, using `pip install` and leaving out compiled `.pyc` files. Versions: Gatelet 0.8.0, Flask 3.1.3, FastAPI 0.168.5 and Bottle 0.13.5. Plain `fastapi` has no server. `fastapi[standard]`, which includes one, installed 59 packages and 57 MB.

## The same API in Gatelet and Flask

Both return a greeting, and refuse `?times=abc` with status 422.

Gatelet:

```python
from gatelet import App

app = App()


@app.get("/hello/{name}")
def hello(name: str, times: int = 1):
    return {"message": f"Hello {name}! " * min(times, 100)}
```

Flask:

```python
from flask import Flask, request

app = Flask(__name__)


@app.get("/hello/<name>")
def hello(name):
    try:
        times = int(request.args.get("times", 1))
    except ValueError:
        return {"errors": {"times": "must be int"}}, 422
    return {"message": f"Hello {name}! " * min(times, 100)}
```

## Common questions

### What is Gatelet?

Gatelet is a small, open-source Python web framework. It checks the type of every URL value before your function runs, and makes Swagger API docs from your routes. The core needs only Python 3.9 or newer.

### Does Gatelet have any dependencies?

No. `pip install gatelet` installs one package. Drivers for databases other than SQLite, cloud secrets, AI providers and the Uvicorn server are optional extras.

### Can Gatelet use Claude, OpenAI or LangChain?

Yes. You write levels of prompts in `prompt.py`, and choose Claude, OpenAI, DeepSeek or another service in `.env`. LangChain and LangGraph are optional. See [AI orchestration](https://gatelet.github.io/ai.html).

### Can Gatelet read and send email?

Yes, with Gmail, Outlook, Resend and any mailbox that has IMAP and SMTP. It needs no extra packages. See [Mail](https://gatelet.github.io/mail.html).

### Is Gatelet ready for production?

Not for a public site. It has no middleware, CORS or request limits yet. It suits learning, prototypes and internal tools.

### Is Gatelet the same as the Gatelet for AI agents?

No. This Gatelet is a Python web framework, installed with `pip install gatelet`. You build web apps with it, and they can also call AI models and use mail. The project at gatelet.dev is a separate tool that controls what AI agents can do in your email and calendar.
