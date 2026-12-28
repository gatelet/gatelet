"""The "gatelet" command: create a project and run it."""
import argparse
import importlib
import os
import secrets
import sys
from pathlib import Path

from . import system_env
from .reload import run_with_reload, snapshot
from .scaffold import add
from .ports import free_port
from .starter import FILES
from .tips import show_tips


def mail(to=None, login=False):
    """Try the mail settings in .env: show the newest mail, or send a test message."""
    from . import mail as box  # loaded only for this command
    try:
        outlook = box.provider() == "outlook"
        if login and not outlook:
            sys.exit("--login is only for Outlook. Other accounts use the keys in .env")
        if outlook and (login or not Path(box.TOKEN_FILE).is_file()):
            ignore(box.TOKEN_FILE)
            box.outlook_sign_in(lambda text: print(text, flush=True))
            print("Signed in to Outlook")
        if to:
            box.send(to, "Test from Gatelet", "Your mail settings work.")
            return print(f"Sent a test message to {to}")
        messages = box.read(5)
    except box.MailError as error:
        sys.exit(str(error))
    for message in messages:
        line = f"{message['date'][:16]}  {message['from']}  {message['subject']}"
        print("".join(letter if letter.isprintable() else " " for letter in line))
    if not messages:
        print("The inbox is empty")


def ignore(name):
    """Keep a private file out of Git."""
    file = Path(".gitignore")
    text = file.read_text(encoding="utf-8-sig") if file.is_file() else ""
    if name not in text.splitlines():
        end = "" if not text or text.endswith("\n") else "\n"
        file.write_text(f"{text}{end}{name}\n", encoding="utf-8")


def new(folder):
    """Write the starter files. Never replaces a file that exists."""
    root = Path(folder)
    if root.exists() and not root.is_dir():
        sys.exit(f"{folder} is a file. Choose another name.")
    existing = [name for name in FILES if (root / name).exists()]
    if existing:
        sys.exit(f"Nothing was created. These files already exist: {', '.join(existing)}")

    for name, text in FILES.items():
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        if name == ".env":
            text = text.replace("$new_key", secrets.token_hex(32))
        file.write_text(text, encoding="utf-8")

    print(f"Created a Gatelet project in {root.resolve()}\n\nNext:")
    if root.resolve() != Path.cwd():
        print(f'  cd "{folder}"' if " " in folder else f"  cd {folder}")
    print("  gatelet run")


def env():
    """Write .env.example, for projects made before it was part of "gatelet new"."""
    file = Path(".env.example")
    if not Path("main.py").is_file():
        sys.exit("There is no main.py in this folder. Go to your project folder first.")
    if file.exists():
        sys.exit("Nothing was created. .env.example already exists.")
    file.write_text(FILES[".env.example"], encoding="utf-8")
    print("Created .env.example. Copy the settings you need into .env")


def run(host=None, port=None, reload=True):
    """Run the "app" in main.py of the current folder."""
    if not Path("main.py").is_file():
        sys.exit("There is no main.py in this folder. Create a project with: gatelet new myapp")
    if reload:
        # Choose the port once, so the address stays the same after a restart
        host = host or os.getenv("HOST", "127.0.0.1")
        port = free_port(host, int(port or os.getenv("PORT", 8000)))
        command = [sys.executable, "-m", "gatelet", "run", "--no-reload"]
        command += ["--host", host, "--port", str(port)]
        # system_env has no .env values, so the app reads a changed .env again
        return run_with_reload(command, {**system_env, "GATELET_TIPS": "1"}, show_tips)
    sys.path.insert(0, str(Path.cwd()))
    app = getattr(importlib.import_module("main"), "app", None)
    if app is None:
        sys.exit("main.py needs a line such as: app = App()")
    app.run(host=host, port=port)


def check():
    """Show the speed tips. Fails if there are any, so it can guard a release."""
    count = show_tips(snapshot())
    if count:
        sys.exit(f"\n{count} speed tip{'s' if count > 1 else ''}. Hide one with: # tip: ok")
    print("No speed tips. Your code looks good.")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gatelet", description="The Gatelet web framework")
    commands = parser.add_subparsers(dest="command", required=True)

    new_command = commands.add_parser("new", help="create a project")
    new_command.add_argument("folder", help="folder name, or . for this folder")

    add_command = commands.add_parser(
        "add", help="create a model, view and controller, or add AI or mail"
    )
    add_command.add_argument("name", nargs="?", help="such as product, ai or mail")

    commands.add_parser("env", help="create .env.example, a list of all settings")

    mail_command = commands.add_parser("mail", help="try the mail settings in .env")
    mail_command.add_argument("--to", help="send a test message to this address")
    mail_command.add_argument("--login", action="store_true", help="sign in to Outlook again")

    commands.add_parser("check", help="show how to make your code faster")

    run_command = commands.add_parser("run", help="run the project in this folder")
    run_command.add_argument("--host")
    run_command.add_argument("--port", type=int)

    run_command.add_argument(
        "--no-reload", action="store_true", help="do not restart when the code changes"
    )

    args = parser.parse_args(argv)
    if args.command == "new":
        new(args.folder)
    elif args.command == "add":
        add(args.name or input("Name, such as product: "))
    elif args.command == "env":
        env()
    elif args.command == "mail":
        mail(args.to, args.login)
    elif args.command == "check":
        check()
    else:
        run(args.host, args.port, reload=not args.no_reload)
