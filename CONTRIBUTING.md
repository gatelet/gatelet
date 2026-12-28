# Work on Gatelet

## Set up

```bash
git clone https://github.com/gatelet/gatelet.git
cd gatelet
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS and Linux
pip install -e .
python -m unittest              # run the tests
python main.py                  # run the sample app
```

## Find your way around

| File | Job |
|---|---|
| `gatelet/app.py` | Routes, requests and replies |
| `gatelet/params.py` | Converts URL text to typed values |
| `gatelet/server.py`, `ports.py` | Built-in server, and finding a free port |
| `gatelet/websocket.py` | WebSocket protocol |
| `gatelet/db.py` | Database connections |
| `gatelet/env.py`, `secrets.py` | Settings and cloud secrets |
| `gatelet/logs.py` | Daily log files |
| `gatelet/views.py` | HTML pages |
| `gatelet/openapi.py` | Swagger page and OpenAPI file |
| `gatelet/ai.py` | AI orchestration: reads `prompt.py` and asks the providers |
| `gatelet/mail.py` | Reads and sends mail |
| `gatelet/scaffold.py` | The `gatelet add` command |
| `gatelet/auth.py` | Password hashes and login tokens |
| `gatelet/body.py` | JSON and form values |
| `gatelet/security.py` | Checks that stop other websites |
| `gatelet/reload.py` | Restart when code changes |
| `gatelet/tips.py` | Speed tips and the `gatelet check` command |
| `gatelet/cli.py`, `starter.py` | The `gatelet` command and the files it creates |

## Rules

1. The core uses only the Python standard library. Drivers stay optional.
2. Keep the code short and easy to read.
3. Every change comes with a test in `tests/`.
4. Update `docs/guide.md`, or `docs/ai.md` and `docs/mail.md`, and `CHANGELOG.md` when behaviour changes.

## Website

The guide page is made from `docs/guide.md`:

```bash
pip install markdown
python site/build.py            # writes site/build/
```

The live site is published by [gatelet.github.io](https://github.com/gatelet/gatelet.github.io), which rebuilds it from this repository every day. To update it sooner, run its **Website** workflow.

## Release (maintainer)

1. Change `version` in `pyproject.toml` and add an entry to `CHANGELOG.md`.
2. Commit and push.
3. Push a tag that matches the version, such as `git tag v0.1.1` and `git push origin v0.1.1`.

GitHub then runs the tests and publishes to PyPI. A version can be published only once.
